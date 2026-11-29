import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from humps import decamelize

import data.db_operations as crud
from models import PatientAssociationsOrm, PatientOrm


@pytest.fixture
def created_patient_ids(database):
    patient_ids: list[str] = []
    yield patient_ids
    for patient_id in patient_ids:
        crud.delete_by(PatientAssociationsOrm, patient_id=patient_id)
        crud.delete_by(PatientOrm, id=patient_id)


def _patient(patient_number: str) -> dict:
    return {
        "id": str(uuid.uuid4()),
        "patient_number": patient_number,
        "name": "Suffix Test",
        "sex": "FEMALE",
        "date_of_birth": "2004-01-01",
        "is_exact_date_of_birth": False,
        "is_pregnant": False,
        "village_number": "1",
        "zone": "1",
        "readings": [],
        "referrals": [],
    }


def _sync(api_post, database, created_patient_ids, patients: list[dict]):
    last_sync = int(time.time()) - 10
    for patient in patients:
        patient["last_edited"] = last_sync + 1
        created_patient_ids.append(patient["id"])
    response = api_post(endpoint=f"/api/sync/patients?since={last_sync}", json=patients)
    database.session.commit()
    return response


def _create(api_post, database, created_patient_ids, patient_number: str):
    patient = _patient(patient_number)
    created_patient_ids.append(patient["id"])
    response = api_post(endpoint="/api/patients", json=patient)
    database.session.commit()
    return response, patient["id"]


def _stored_number(patient_id: str):
    return crud.read(PatientOrm, id=patient_id).patient_number


def test_sync_first_upload_keeps_number_and_later_upload_gets_suffix(
    database, api_post, created_patient_ids
):
    phone_a, phone_b = _patient("SFX-66"), _patient("SFX-66")

    assert _sync(api_post, database, created_patient_ids, [phone_a]).status_code == 200
    response = _sync(api_post, database, created_patient_ids, [phone_b])

    assert response.status_code == 200
    assert _stored_number(phone_a["id"]) == "SFX-66"
    assert _stored_number(phone_b["id"]) == "SFX-66(1)"
    downloaded = {
        patient["id"]: patient["patient_number"]
        for patient in decamelize(response.json())["patients"]
    }
    assert downloaded[phone_b["id"]] == "SFX-66(1)"


def test_sync_duplicates_in_same_upload_get_suffixes(
    database, api_post, created_patient_ids
):
    patients = [_patient("SFX-BATCH"), _patient("SFX-BATCH"), _patient("SFX-BATCH")]

    response = _sync(api_post, database, created_patient_ids, patients)

    assert response.status_code == 200
    assert [_stored_number(patient["id"]) for patient in patients] == [
        "SFX-BATCH",
        "SFX-BATCH(1)",
        "SFX-BATCH(2)",
    ]


def test_concurrent_uploads_get_unique_numbers(database, api_post, created_patient_ids):
    patients = [_patient("SFX-RACE") for _ in range(8)]
    created_patient_ids.extend(patient["id"] for patient in patients)
    last_sync = int(time.time()) - 10

    def upload(index: int) -> int:
        patient = patients[index]
        if index % 2:
            patient["last_edited"] = last_sync + 1
            endpoint, body = f"/api/sync/patients?since={last_sync}", [patient]
        else:
            endpoint, body = "/api/patients", patient
        return api_post(endpoint=endpoint, json=body).status_code

    with ThreadPoolExecutor(len(patients)) as executor:
        status_codes = list(executor.map(upload, range(len(patients))))
    database.session.commit()

    assert set(status_codes) <= {200, 201}
    assert sorted(_stored_number(patient["id"]) for patient in patients) == [
        "SFX-RACE",
        *(f"SFX-RACE({n})" for n in range(1, 8)),
    ]


def test_create_uses_next_suffix_after_highest(
    database, api_post, patient_factory, created_patient_ids
):
    patient_factory.create(id=str(uuid.uuid4()), patient_number="SFX-HI")
    patient_factory.create(id=str(uuid.uuid4()), patient_number="SFX-HI(3)")

    response, patient_id = _create(api_post, database, created_patient_ids, "SFX-HI")

    assert response.status_code == 201
    assert response.json()["patientNumber"] == "SFX-HI(4)"
    assert _stored_number(patient_id) == "SFX-HI(4)"


def test_create_with_taken_suffixed_number_uses_next_suffix(
    database, api_post, patient_factory, created_patient_ids
):
    patient_factory.create(id=str(uuid.uuid4()), patient_number="SFX-TYPED")
    patient_factory.create(id=str(uuid.uuid4()), patient_number="SFX-TYPED(1)")

    _, patient_id = _create(api_post, database, created_patient_ids, "SFX-TYPED(1)")

    assert _stored_number(patient_id) == "SFX-TYPED(2)"


def test_create_keeps_unused_suffixed_number(
    database, api_post, patient_factory, created_patient_ids
):
    patient_factory.create(id=str(uuid.uuid4()), patient_number="SFX-FREE")

    _, patient_id = _create(api_post, database, created_patient_ids, "SFX-FREE(5)")

    assert _stored_number(patient_id) == "SFX-FREE(5)"


def test_create_duplicate_check_ignores_case(
    database, api_post, patient_factory, created_patient_ids
):
    patient_factory.create(id=str(uuid.uuid4()), patient_number="sfx-case")

    _, patient_id = _create(api_post, database, created_patient_ids, "SFX-CASE")

    assert _stored_number(patient_id) == "SFX-CASE(1)"


@pytest.mark.parametrize("patient_number", ["SFX-WS ", " SFX-WS", " SFX-WS(1) "])
def test_create_trims_whitespace_before_duplicate_check(
    database, api_post, patient_factory, created_patient_ids, patient_number
):
    patient_factory.create(id=str(uuid.uuid4()), patient_number="SFX-WS")
    patient_factory.create(id=str(uuid.uuid4()), patient_number="SFX-WS(1)")

    _, patient_id = _create(api_post, database, created_patient_ids, patient_number)

    assert _stored_number(patient_id) == "SFX-WS(2)"


def test_create_keeps_unused_number_without_whitespace(
    database, api_post, created_patient_ids
):
    _, patient_id = _create(api_post, database, created_patient_ids, " SFX-TRIM ")

    assert _stored_number(patient_id) == "SFX-TRIM"


def test_create_treats_like_wildcards_literally(
    database, api_post, patient_factory, created_patient_ids
):
    patient_factory.create(id=str(uuid.uuid4()), patient_number="SFX_%")
    patient_factory.create(id=str(uuid.uuid4()), patient_number="SFXA1(7)")

    _, patient_id = _create(api_post, database, created_patient_ids, "SFX_%")

    assert _stored_number(patient_id) == "SFX_%(1)"


def test_create_rejects_suffix_longer_than_limit(
    database, api_post, patient_factory, created_patient_ids
):
    long_number = "SFX-" + "9" * 46
    patient_factory.create(id=str(uuid.uuid4()), patient_number=long_number)

    response, patient_id = _create(api_post, database, created_patient_ids, long_number)

    assert response.status_code == 409
    assert crud.read(PatientOrm, id=patient_id) is None


def test_sync_reports_suffix_longer_than_limit(
    database, api_post, patient_factory, created_patient_ids
):
    long_number = "SFX-" + "8" * 46
    patient_factory.create(id=str(uuid.uuid4()), patient_number=long_number)
    patient = _patient(long_number)

    response = _sync(api_post, database, created_patient_ids, [patient])

    assert response.status_code == 207
    errors = decamelize(response.json())["errors"]
    assert [error["patient_id"] for error in errors] == [patient["id"]]
    assert crud.read(PatientOrm, id=patient["id"]) is None


def test_patients_without_number_are_not_suffixed(
    database, api_post, created_patient_ids
):
    patients = [_patient(""), _patient("")]
    for patient in patients:
        del patient["patient_number"]

    response = _sync(api_post, database, created_patient_ids, patients)

    assert response.status_code == 200
    assert [_stored_number(patient["id"]) for patient in patients] == [None, None]


def test_editing_number_to_a_used_one_is_not_suffixed(
    api_get, api_put, patient_factory
):
    patient_factory.create(id=str(uuid.uuid4()), patient_number="SFX-EDIT")
    patient_id = str(uuid.uuid4())
    patient_factory.create(id=patient_id, patient_number="SFX-OTHER")

    patient = decamelize(api_get(f"/api/patients/{patient_id}/info").json())
    patient["patient_number"] = "SFX-EDIT"
    response = api_put(endpoint=f"/api/patients/{patient_id}/info", json=patient)

    assert response.status_code == 200
    assert _stored_number(patient_id) == "SFX-EDIT"
