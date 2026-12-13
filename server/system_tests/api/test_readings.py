import pytest
from humps import decamelize

import data.db_operations as crud
from common.print_utils import pretty_print
from models import ReadingOrm, ReferralOrm


def test_invalid_reading_not_created(
    patient_id,
    reading_id,
    reading,
    patient_factory,
    api_post,
):
    patient_factory.create(id=patient_id)
    # Removed systolic_blood_pressure to make the reading invalid
    del reading["systolic_blood_pressure"]

    response = api_post(endpoint="/api/readings", json=reading)
    response_body = decamelize(response.json())
    pretty_print(response_body)
    assert response.status_code == 422
    assert crud.read(ReadingOrm, id=reading_id) is None


@pytest.fixture
def reading_id():
    return "9771e6ee-81af-41a4-afff-9676cadcc00a"


@pytest.mark.parametrize("endpoint", ["/api/readings", "/api/sync/readings?since=0"])
def test_mobile_reading_keeps_event_data_and_uses_signed_in_actor(
    patient_factory, api_post, endpoint
):
    patient = patient_factory.create()
    body = {
        "id": "mobile-reading-contract",
        "patientId": patient.id,
        "systolicBloodPressure": 110,
        "diastolicBloodPressure": 80,
        "heartRate": 70,
        "symptoms": ["Headache"],
        "dateTaken": 1704067200,
        "lastEdited": 1704067210,
        "dateRetestNeeded": 1704068100,
        "userId": 2,
    }
    try:
        response = api_post(
            endpoint=endpoint, json=[body] if "/sync/" in endpoint else body
        )

        assert response.status_code == (200 if "/sync/" in endpoint else 201)
        crud.db_session.rollback()
        stored = crud.read(ReadingOrm, id=body["id"])
        assert stored.user_id == 1
        assert stored.date_taken == body["dateTaken"]
        assert stored.last_edited == body["lastEdited"]
        assert stored.date_retest_needed == body["dateRetestNeeded"]
        assert stored.symptoms == "Headache"
    finally:
        crud.delete_by(ReadingOrm, id=body["id"])


@pytest.mark.parametrize(
    "retest_fields, expected_date",
    [
        ({"dateRetestNeeded": 1704068100}, 1704068100),
        ({"dateRetestNeeded": None}, None),
        ({}, None),
    ],
    ids=["reschedule", "clear-null", "clear-omitted"],
)
def test_reading_sync_updates_only_retest_date(
    patient_factory, reading_factory, api_post, retest_fields, expected_date
):
    patient = patient_factory.create()
    reading = reading_factory.create(
        patient_id=patient.id, user_id=2, date_retest_needed=1704067500
    )
    body = {
        "id": reading.id,
        "patientId": patient.id,
        "systolicBloodPressure": 160,
        "diastolicBloodPressure": 110,
        "heartRate": 100,
        "userId": 1,
        **retest_fields,
    }

    response = api_post(endpoint="/api/sync/readings?since=0", json=[body])

    assert response.status_code == 200
    crud.db_session.rollback()
    stored = crud.read(ReadingOrm, id=reading.id)
    assert stored.date_retest_needed == expected_date
    assert stored.user_id == 2
    assert stored.systolic_blood_pressure == 110


URINE_TEST = {
    "leukocytes": "+",
    "nitrites": "++",
    "glucose": "NAD",
    "protein": "+++",
    "blood": "NAD",
}


def _edit_body(**overrides):
    return {
        "systolicBloodPressure": 170,
        "diastolicBloodPressure": 115,
        "heartRate": 90,
        "symptoms": ["Headache", "Blurred vision"],
        "isFlaggedForFollowUp": True,
        **overrides,
    }


def _stored_reading(reading_id):
    crud.db_session.rollback()
    return crud.read(ReadingOrm, id=reading_id)


def test_edit_reading_updates_fields_and_color(
    patient_factory, reading_factory, api_put
):
    patient = patient_factory.create()
    reading = reading_factory.create(patient_id=patient.id, user_id=2)
    assert _stored_reading(reading.id).traffic_light_status == "GREEN"
    crud.db_session.query(ReadingOrm).filter_by(id=reading.id).update(
        {"last_edited": 1000}
    )
    crud.db_session.commit()

    response = api_put(endpoint=f"/api/readings/{reading.id}", json=_edit_body())

    assert response.status_code == 200
    body = response.json()
    assert body["trafficLightStatus"] == "RED_UP"
    assert body["symptoms"] == ["Headache", "Blurred vision"]
    stored = _stored_reading(reading.id)
    assert stored.systolic_blood_pressure == 170
    assert stored.diastolic_blood_pressure == 115
    assert stored.heart_rate == 90
    assert stored.symptoms == "Headache,Blurred vision"
    assert stored.is_flagged_for_follow_up is True
    assert stored.traffic_light_status == "RED_UP"
    assert stored.last_edited > 1000
    assert stored.patient_id == patient.id
    assert stored.date_taken == 1594514397
    assert stored.user_id == 2


def test_edit_reading_keeps_referral(
    patient_factory, reading_factory, referral_factory, api_put
):
    patient = patient_factory.create()
    referral = referral_factory.create(patient_id=patient.id)
    reading = reading_factory.create(
        patient_id=patient.id,
        referral_id=referral.id,
        systolic_blood_pressure=170,
        diastolic_blood_pressure=115,
    )

    response = api_put(
        endpoint=f"/api/readings/{reading.id}",
        json=_edit_body(systolicBloodPressure=110, diastolicBloodPressure=80),
    )

    assert response.status_code == 200
    stored = _stored_reading(reading.id)
    assert stored.traffic_light_status == "GREEN"
    assert stored.referral_id == referral.id
    assert crud.read(ReferralOrm, id=referral.id) is not None


def test_edit_reading_adds_changes_and_removes_urine_test(
    patient_factory, reading_factory, api_put
):
    patient = patient_factory.create()
    reading = reading_factory.create(patient_id=patient.id)
    endpoint = f"/api/readings/{reading.id}"

    response = api_put(endpoint=endpoint, json=_edit_body(urineTests=URINE_TEST))
    assert response.status_code == 200
    urine_test = response.json()["urineTests"]
    assert {field: urine_test[field] for field in URINE_TEST} == URINE_TEST
    urine_test_id = _stored_reading(reading.id).urine_tests.id

    changed = {**URINE_TEST, "glucose": "+"}
    response = api_put(endpoint=endpoint, json=_edit_body(urineTests=changed))
    assert response.status_code == 200
    stored = _stored_reading(reading.id)
    assert stored.urine_tests.id == urine_test_id
    assert stored.urine_tests.glucose == "+"

    response = api_put(endpoint=endpoint, json=_edit_body(urineTests=None))
    assert response.status_code == 200
    assert "urineTests" not in response.json()
    assert _stored_reading(reading.id).urine_tests is None


def test_edit_reading_clears_symptoms(patient_factory, reading_factory, api_put):
    patient = patient_factory.create()
    reading = reading_factory.create(patient_id=patient.id, symptoms="Headache")

    response = api_put(
        endpoint=f"/api/readings/{reading.id}", json=_edit_body(symptoms=[])
    )

    assert response.status_code == 200
    assert response.json()["symptoms"] == []
    assert _stored_reading(reading.id).symptoms == ""


@pytest.mark.parametrize(
    "body",
    [
        _edit_body(dateTaken=1),
        _edit_body(patientId="another-patient"),
        _edit_body(referral={"healthFacilityName": "H0000"}),
        _edit_body(systolicBloodPressure=None),
        {"diastolicBloodPressure": 115, "heartRate": 90},
    ],
    ids=["date-taken", "patient", "referral", "null-bp", "missing-bp"],
)
def test_invalid_reading_edit_changes_nothing(
    patient_factory, reading_factory, api_put, body
):
    patient = patient_factory.create()
    reading = reading_factory.create(patient_id=patient.id)
    before = _stored_reading(reading.id)
    original = (
        before.systolic_blood_pressure,
        before.date_taken,
        before.patient_id,
        before.last_edited,
    )

    response = api_put(endpoint=f"/api/readings/{reading.id}", json=body)

    assert response.status_code == 422
    after = _stored_reading(reading.id)
    assert (
        after.systolic_blood_pressure,
        after.date_taken,
        after.patient_id,
        after.last_edited,
    ) == original


def test_edit_unknown_reading_returns_404(api_put):
    response = api_put(endpoint="/api/readings/no-such-reading", json=_edit_body())

    assert response.status_code == 404


def _sync_edit(api_post, reading, since, **overrides):
    body = {
        "id": reading.id,
        "patientId": reading.patient_id,
        "dateRetestNeeded": 1704068100,
        **_edit_body(**overrides),
    }
    response = api_post(endpoint=f"/api/sync/readings?since={since}", json=[body])
    returned = {r["id"]: r for r in decamelize(response.json()).get("readings", [])}
    return response, returned


def _reading_edited_at(reading_factory, patient_id, last_edited):
    reading = reading_factory.create(patient_id=patient_id)
    crud.db_session.query(ReadingOrm).filter_by(id=reading.id).update(
        {"last_edited": last_edited}
    )
    crud.db_session.commit()
    return reading


def test_sync_edit_with_current_base_is_applied(
    patient_factory, reading_factory, api_post
):
    patient = patient_factory.create()
    reading = _reading_edited_at(reading_factory, patient.id, 1000)

    response, returned = _sync_edit(
        api_post, reading, since=2000, base=1000, urineTests=URINE_TEST
    )

    assert response.status_code == 200
    stored = _stored_reading(reading.id)
    assert stored.systolic_blood_pressure == 170
    assert stored.symptoms == "Headache,Blurred vision"
    assert stored.traffic_light_status == "RED_UP"
    assert stored.urine_tests.protein == "+++"
    assert stored.date_retest_needed == 1704068100
    assert stored.last_edited > 2000
    assert returned[reading.id]["traffic_light_status"] == "RED_UP"


def test_sync_edit_with_stale_base_is_ignored(
    patient_factory, reading_factory, api_post
):
    patient = patient_factory.create()
    reading = _reading_edited_at(reading_factory, patient.id, 1000)

    response, returned = _sync_edit(api_post, reading, since=5000, base=900)

    assert response.status_code == 200
    stored = _stored_reading(reading.id)
    assert stored.systolic_blood_pressure == 110
    assert stored.traffic_light_status == "GREEN"
    assert stored.last_edited == 1000
    assert returned[reading.id]["systolic_blood_pressure"] == 110


def test_sync_edit_cannot_move_reading_to_another_patient(
    patient_factory, reading_factory, api_post
):
    patient = patient_factory.create()
    other_patient = patient_factory.create()
    reading = _reading_edited_at(reading_factory, patient.id, 1000)
    body = {
        "id": reading.id,
        "patientId": other_patient.id,
        "base": 1000,
        **_edit_body(),
    }

    response = api_post(endpoint="/api/sync/readings?since=0", json=[body])

    assert response.status_code == 207
    stored = _stored_reading(reading.id)
    assert stored.patient_id == patient.id
    assert stored.systolic_blood_pressure == 110


def test_sync_new_reading_keeps_urine_test(patient_factory, api_post):
    patient = patient_factory.create()
    body = {
        "id": "sync-reading-with-urine-test",
        "patientId": patient.id,
        **_edit_body(urineTests=URINE_TEST),
    }
    try:
        response = api_post(endpoint="/api/sync/readings?since=0", json=[body])

        assert response.status_code == 200
        stored = _stored_reading(body["id"])
        assert stored.urine_tests is not None
        assert stored.urine_tests.leukocytes == "+"
    finally:
        crud.delete_by(ReadingOrm, id=body["id"])
