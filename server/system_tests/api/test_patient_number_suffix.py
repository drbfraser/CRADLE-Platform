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


def _edit(database, api_get, api_put, patient_id: str, **changes):
    patient = decamelize(api_get(f"/api/patients/{patient_id}/info").json())
    patient.update(changes)
    response = api_put(endpoint=f"/api/patients/{patient_id}/info", json=patient)
    database.session.commit()
    return response


def _sync_edit(database, api_post, patients: list[tuple[str, str]]):
    database.session.commit()
    last_sync = int(time.time()) - 10
    body = []
    for patient_id, patient_number in patients:
        server_patient = crud.read(PatientOrm, id=patient_id)
        body.append(
            {
                "id": patient_id,
                "patient_number": patient_number,
                "name": server_patient.name,
                "sex": server_patient.sex.value,
                "date_of_birth": str(server_patient.date_of_birth),
                "is_exact_date_of_birth": server_patient.is_exact_date_of_birth,
                "last_edited": last_sync + 1,
                "base": server_patient.last_edited,
            }
        )
    response = api_post(endpoint=f"/api/sync/patients?since={last_sync}", json=body)
    database.session.commit()
    return response


def test_edit_to_used_number_gets_suffix(database, api_get, api_put, patient_factory):
    patient_factory.create(id=str(uuid.uuid4()), patient_number="SFX-EDIT")
    patient_id = str(uuid.uuid4())
    patient_factory.create(id=patient_id, patient_number="SFX-OTHER")

    response = _edit(database, api_get, api_put, patient_id, patient_number="SFX-EDIT")

    assert response.status_code == 200
    assert response.json()["patientNumber"] == "SFX-EDIT(1)"
    assert _stored_number(patient_id) == "SFX-EDIT(1)"


def test_edit_back_to_base_number_keeps_own_suffix(
    database, api_get, api_put, patient_factory
):
    patient_factory.create(id=str(uuid.uuid4()), patient_number="SFX-BACK")
    patient_id = str(uuid.uuid4())
    patient_factory.create(id=patient_id, patient_number="SFX-BACK(1)")

    _edit(database, api_get, api_put, patient_id, patient_number="SFX-BACK")

    assert _stored_number(patient_id) == "SFX-BACK(1)"


@pytest.mark.parametrize(
    ("typed", "expected"),
    [
        ("SFX-ABC", "SFX-ABC(1)"),
        ("SFX-ABC(2)", "SFX-ABC(1)"),
        ("SFX-ABC(5)", "SFX-ABC(5)"),
    ],
)
def test_edit_within_own_suffix_group_keeps_own_suffix_when_taken(
    database, api_get, api_put, patient_factory, typed, expected
):
    patient_factory.create(id=str(uuid.uuid4()), patient_number="SFX-ABC")
    patient_id = str(uuid.uuid4())
    patient_factory.create(id=patient_id, patient_number="SFX-ABC(1)")
    patient_factory.create(id=str(uuid.uuid4()), patient_number="SFX-ABC(2)")

    response = _edit(database, api_get, api_put, patient_id, patient_number=typed)

    assert response.status_code == 200
    assert _stored_number(patient_id) == expected


def test_edit_from_other_group_uses_next_suffix(
    database, api_get, api_put, patient_factory
):
    patient_factory.create(id=str(uuid.uuid4()), patient_number="SFX-GRP")
    patient_factory.create(id=str(uuid.uuid4()), patient_number="SFX-GRP(2)")
    patient_id = str(uuid.uuid4())
    patient_factory.create(id=patient_id, patient_number="SFX-ELSE")

    _edit(database, api_get, api_put, patient_id, patient_number="SFX-GRP")

    assert _stored_number(patient_id) == "SFX-GRP(3)"


def test_sync_edit_back_to_base_number_keeps_own_suffix(
    database, api_post, patient_factory
):
    patient_factory.create(id=str(uuid.uuid4()), patient_number="SFX-VHT")
    patient_id = str(uuid.uuid4())
    patient_factory.create(id=patient_id, patient_number="SFX-VHT(1)")
    patient_factory.create(id=str(uuid.uuid4()), patient_number="SFX-VHT(2)")

    response = _sync_edit(database, api_post, [(patient_id, "SFX-VHT")])

    assert response.status_code == 200
    assert _stored_number(patient_id) == "SFX-VHT(1)"
    downloaded = {
        patient["id"]: patient["patient_number"]
        for patient in decamelize(response.json())["patients"]
    }
    assert downloaded[patient_id] == "SFX-VHT(1)"


def test_edit_to_own_number_with_different_case_is_not_suffixed(
    database, api_get, api_put, patient_factory
):
    patient_id = str(uuid.uuid4())
    patient_factory.create(id=patient_id, patient_number="sfx-own")

    _edit(database, api_get, api_put, patient_id, patient_number="SFX-OWN")

    assert _stored_number(patient_id) == "SFX-OWN"


def test_edit_other_fields_keeps_existing_duplicate(
    database, api_get, api_put, patient_factory
):
    patient_factory.create(id=str(uuid.uuid4()), patient_number="SFX-DUP")
    patient_id = str(uuid.uuid4())
    patient_factory.create(id=patient_id, patient_number="SFX-DUP")

    response = _edit(database, api_get, api_put, patient_id, name="Renamed")

    assert response.status_code == 200
    patient = crud.read(PatientOrm, id=patient_id)
    assert (patient.name, patient.patient_number) == ("Renamed", "SFX-DUP")


def test_edit_can_clear_number(database, api_get, api_put, patient_factory):
    patient_id = str(uuid.uuid4())
    patient_factory.create(id=patient_id, patient_number="SFX-CLEAR")

    response = _edit(database, api_get, api_put, patient_id, patient_number="")

    assert response.status_code == 200
    assert _stored_number(patient_id) == ""


def test_edit_rejects_suffix_longer_than_limit(
    database, api_get, api_put, patient_factory
):
    long_number = "SFX-" + "7" * 46
    patient_factory.create(id=str(uuid.uuid4()), patient_number=long_number)
    patient_id = str(uuid.uuid4())
    patient_factory.create(id=patient_id, patient_number="SFX-LONG")

    response = _edit(database, api_get, api_put, patient_id, patient_number=long_number)

    assert response.status_code == 409
    assert _stored_number(patient_id) == "SFX-LONG"


def test_edit_with_base_updates_last_edited_when_suffixed(
    database, api_get, api_put, patient_factory
):
    patient_factory.create(id=str(uuid.uuid4()), patient_number="SFX-BASE")
    patient_id = str(uuid.uuid4())
    patient_factory.create(id=patient_id, patient_number="SFX-MINE", last_edited=5)

    response = _edit(
        database,
        api_get,
        api_put,
        patient_id,
        patient_number="SFX-BASE",
        last_edited=6,
        base=5,
    )

    assert response.status_code == 200
    patient = crud.read(PatientOrm, id=patient_id)
    assert patient.patient_number == "SFX-BASE(1)"
    assert patient.last_edited > 6


def test_sync_edit_to_used_number_gets_suffix(database, api_post, patient_factory):
    patient_factory.create(id=str(uuid.uuid4()), patient_number="SFX-SYNC")
    patient_id = str(uuid.uuid4())
    patient_factory.create(id=patient_id, patient_number="SFX-MINE-2")

    response = _sync_edit(database, api_post, [(patient_id, "SFX-SYNC")])

    assert response.status_code == 200
    assert _stored_number(patient_id) == "SFX-SYNC(1)"
    downloaded = {
        patient["id"]: patient["patient_number"]
        for patient in decamelize(response.json())["patients"]
    }
    assert downloaded[patient_id] == "SFX-SYNC(1)"


def test_sync_edits_to_same_new_number_get_suffixes(
    database, api_post, patient_factory
):
    patient_ids = [str(uuid.uuid4()), str(uuid.uuid4())]
    patient_factory.create(id=patient_ids[0], patient_number="SFX-A")
    patient_factory.create(id=patient_ids[1], patient_number="SFX-B")

    response = _sync_edit(
        database, api_post, [(patient_ids[0], "SFX-NEW"), (patient_ids[1], "SFX-NEW")]
    )

    assert response.status_code == 200
    assert [_stored_number(patient_id) for patient_id in patient_ids] == [
        "SFX-NEW",
        "SFX-NEW(1)",
    ]


def test_sync_edit_without_number_change_keeps_existing_duplicate(
    database, api_post, patient_factory
):
    patient_factory.create(id=str(uuid.uuid4()), patient_number="SFX-SAME")
    patient_id = str(uuid.uuid4())
    patient_factory.create(id=patient_id, patient_number="SFX-SAME")

    response = _sync_edit(database, api_post, [(patient_id, "SFX-SAME")])

    assert response.status_code == 200
    assert _stored_number(patient_id) == "SFX-SAME"
