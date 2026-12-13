from functools import cache
from typing import Any, Callable, NamedTuple, Optional, Union, cast

from flask_openapi3.blueprint import APIBlueprint
from flask_openapi3.models.tag import Tag
from marshmallow import ValidationError
from pydantic import Field, RootModel

import data.db_operations as crud
from api.authorization import (
    allow_any_authenticated_user,
    scope_deleted_patient_query,
    scope_patient_query,
)
from common import user_utils
from common.commonUtil import get_current_time
from common.patient_utils import PATIENT_ID_DELETED_MSG, PATIENT_NOT_FOUND_MSG
from common.user_utils import UserDict
from data import orm_serializer
from models import (
    DeletedPatientOrm,
    MedicalRecordOrm,
    PatientAssociationsOrm,
    PatientOrm,
    PregnancyOrm,
    ReadingOrm,
    ReferralOrm,
)
from service import invariant, serialize, view
from service.patient_authorization import (
    ReferralAction,
    can_access_patient,
    can_assign_existing_patient,
    can_perform_referral_action,
)
from service.patient_number import PatientNumberAssigner
from service.reading_edit import apply_reading_edit
from service.workflow.workflow_service import (
    WorkflowService,
    _resolve_workflow_template_text,
)
from service.workflow.workflow_sync import save_workflow_sync
from validation import CradleBaseModel
from validation.assessments import AssessmentResponse
from validation.patients import PatientWithHistory, SyncPatientRequest
from validation.readings import ReadingResponse, SyncReadingRequest
from validation.referrals import CreateReferralRequest, ReferralResponse
from validation.workflow_api_models import SyncWorkflowInstanceRequest
from validation.workflow_models import WorkflowInstanceModel, WorkflowTemplateModel

# /api/sync
api_sync = APIBlueprint(
    name="sync",
    import_name=__name__,
    url_prefix="/sync",
    abp_tags=[Tag(name="Sync", description="")],
    abp_security=[{"jwt": []}],
)


class ModelData(NamedTuple):
    key_value: Union[str, int]
    values: dict


class LastSyncQueryParam(CradleBaseModel):
    since: int = Field(..., description="Timestamp of last sync.")


class SyncPatientsBody(RootModel[list[SyncPatientRequest]]):
    model_config = dict(openapi_extra={"description": "List of Patient objects."})  # type: ignore[reportAssignmentType]


class SyncReadingsBody(RootModel[list[SyncReadingRequest]]):
    model_config = dict(openapi_extra={"description": "List of Reading objects."})  # type: ignore[reportAssignmentType]


class SyncReferralsBody(RootModel[list[CreateReferralRequest]]):
    model_config = dict(openapi_extra={"description": "List of Referral objects."})  # type: ignore[reportAssignmentType]


class SyncWorkflowInstancesBody(RootModel[list[SyncWorkflowInstanceRequest]]):
    model_config = dict(
        openapi_extra={"description": "List of Workflow Instance objects."}
    )  # type: ignore[reportAssignmentType]


class SyncPatientsResponse(CradleBaseModel):
    patients: list[PatientWithHistory]


# /api/sync/patients [POST]
@api_sync.post("/patients", responses={200: SyncPatientsResponse})
def sync_patients(query: LastSyncQueryParam, body: SyncPatientsBody):
    """Sync Patients"""
    with PatientNumberAssigner() as patient_numbers:
        return _sync_patients(query, body, patient_numbers)


def _sync_patients(
    query: LastSyncQueryParam,
    body: SyncPatientsBody,
    patient_numbers: PatientNumberAssigner,
):
    current_user = user_utils.get_current_user_from_jwt()
    last_sync = query.since

    mobile_patients = body.root
    status_code = 200
    errors: list[dict] = list()
    patients_to_create: list[PatientOrm] = list()
    pregnancies_to_create: list[PregnancyOrm] = list()
    medical_records_to_create: list[MedicalRecordOrm] = list()
    drug_records_to_create: list[MedicalRecordOrm] = list()
    associations_to_create: list[PatientAssociationsOrm] = list()
    patients_to_update: list[ModelData] = list()
    pregnancies_to_update: list[ModelData] = list()
    models_list = [
        patients_to_create,
        pregnancies_to_create,
        medical_records_to_create,
        drug_records_to_create,
        associations_to_create,
        patients_to_update,
        pregnancies_to_update,
    ]
    for mobile_patient in mobile_patients:
        patient_id = mobile_patient.id
        # Loop variables each holding a singular model corresponding to a list in models_list
        patient_to_create = None
        pregnancy_to_create = None
        medical_record_to_create = None
        drug_record_to_create = None
        assessment_to_create = None
        patient_to_update = None
        pregnancy_to_update = None
        mobile_patient_dict = mobile_patient.model_dump()
        try:
            server_patient = crud.read(PatientOrm, id=patient_id)
            if server_patient is None:
                if crud.read(DeletedPatientOrm, patient_id=patient_id) is not None:
                    # Deleted IDs can't be reused. Reported as an error rather than
                    # skipped, so a new patient created offline with this ID isn't
                    # silently lost; a stale copy is removed by the device after
                    # checking /sync/deleted_patients.
                    raise ValidationError(PATIENT_ID_DELETED_MSG.format(patient_id))
                """
                TODO: Why are these functions called `deserialize`?
                TODO: Why aren't the marshal/unmarshal functions being used??
                TODO: Why does it return a dict or a database model???
                TODO: WHY DO PEOPLE NOT TYPE ANNOTATE THEIR FUNCTIONS????
                """
                patient_to_create = serialize.deserialize_patient(
                    mobile_patient_dict, shallow=False
                )
            else:
                if not can_access_patient(current_user, patient_id):
                    raise ValidationError("Not authorized to sync this patient.")
                if (
                    mobile_patient_dict.get("last_edited") is not None
                    and mobile_patient_dict["last_edited"] > last_sync
                ) and (
                    mobile_patient_dict.get("base") is not None
                    and mobile_patient_dict["base"] == server_patient.last_edited
                ):
                    # Otherwise, patient personal info has been edited on Android or has
                    # been edited on the server; in the latter case personal info on Android
                    # will be overridden if sync succeeds
                    values = serialize.deserialize_patient(
                        mobile_patient_dict, partial=True
                    )
                    patient_to_update = ModelData(patient_id, values)

                if mobile_patient_dict.get("medical_last_edited") is not None:
                    medical_record_to_create = serialize.deserialize_medical_record(
                        mobile_patient_dict, False
                    )

                if mobile_patient_dict.get("drug_last_edited") is not None:
                    drug_record_to_create = serialize.deserialize_medical_record(
                        mobile_patient_dict, True
                    )

                # Variables for checking conflicts with new pregnancy in the next condition block
                pregnancy_id = None
                pregnancy_end_date = None
                if mobile_patient_dict.get("pregnancy_end_date") is not None:
                    """
                    TODO: Why is this a dict or a Pregnancy ORM model?
                    Why is it just called 'values' and not something more descriptive?
                    This entire file needs to be massively refactored.
                    """
                    values = serialize.deserialize_pregnancy(
                        mobile_patient_dict, partial=True
                    )
                    pregnancy = crud.read(
                        PregnancyOrm, id=mobile_patient_dict.get("pregnancy_id")
                    )
                    if pregnancy is None or pregnancy.patient_id != patient_id:
                        err = _to_string("pregnancy_id", "invalid")
                        raise ValidationError(err)
                    pregnancy_id = pregnancy.id
                    pregnancy_end_date = pregnancy.end_date
                    if pregnancy_end_date is None:
                        # Otherwise, pregnancy has been edited on server; end date inputted
                        # on Android will be discarded if sync succeeds
                        pregnancy_end_date = values["end_date"]
                        if (
                            pregnancy.start_date >= pregnancy_end_date
                            or crud.has_conflicting_pregnancy_record(
                                patient_id,
                                pregnancy.start_date,
                                pregnancy_end_date,
                                pregnancy_id,
                            )
                        ):
                            err = _to_string("pregnancy_end_date", "conflict")
                            raise ValidationError(err)
                        pregnancy_to_update = ModelData(pregnancy_id, values)

                if (
                    mobile_patient_dict.get("pregnancy_start_date") is not None
                    and mobile_patient_dict.get("pregnancy_id") is None
                ) or (
                    mobile_patient_dict.get("pregnancy_start_date") is not None
                    and mobile_patient_dict.get("pregnancy_end_date") is not None
                ):
                    # TODO: PLEASE GIVE MEANINGFUL NAMES TO YOUR VARIABLES!!!
                    # TODO: DON'T NAME THEM "model" or "values"
                    model = serialize.deserialize_pregnancy(mobile_patient_dict)

                    if (
                        pregnancy_end_date and model.start_date <= pregnancy_end_date
                    ) or crud.has_conflicting_pregnancy_record(
                        patient_id,
                        model.start_date,
                        pregnancy_id=pregnancy_id,
                    ):
                        err = _to_string("pregnancy_start_date", "conflict")
                        raise ValidationError(err)
                    pregnancy_to_create = model

            if server_patient is None or can_assign_existing_patient(current_user):
                association = {
                    "patient_id": patient_id,
                    "health_facility_name": current_user.get("health_facility_name"),
                    "user_id": current_user["id"],
                }
                if crud.read(PatientAssociationsOrm, **association) is None:
                    assessment_to_create = orm_serializer.unmarshal(
                        PatientAssociationsOrm, association
                    )

            if patient_to_create:
                patient_numbers.assign(patient_to_create)
            elif patient_to_update and "patient_number" in patient_to_update[1]:
                _, values = patient_to_update
                number = patient_numbers.next_free_on_edit(
                    patient_id, server_patient.patient_number, values["patient_number"]
                )
                if number != values["patient_number"]:
                    values["patient_number"] = number
                    # So the device that uploaded the edit downloads the new number.
                    values["last_edited"] = get_current_time()

            # Queue models as validation completes without exceptions
            # Why is it being done like this? This seems needlessly convoluted.
            models = [
                patient_to_create,
                pregnancy_to_create,
                medical_record_to_create,
                drug_record_to_create,
                assessment_to_create,
                patient_to_update,
                pregnancy_to_update,
            ]
            for m, ms in zip(models, models_list):
                if m:
                    ms.append(m)
        except Exception as err:
            errors.append({"patient_id": patient_id, "errors": str(err)})
            print(str(err))
            status_code = 207

    with crud.db_session.begin_nested():
        # Create and update patients in the database
        for models in models_list[:5]:
            if models:
                crud.create_all(models, autocommit=False)
        for data in patients_to_update:
            print("data:")
            print(data)
            crud.update(
                PatientOrm,
                data.values,
                autocommit=False,
                id=data.key_value,
            )
        for data in pregnancies_to_update:
            crud.update(PregnancyOrm, data.values, autocommit=False, id=data.key_value)
    crud.db_session.commit()
    patient_numbers.release()

    # Read all patients that have been created or updated since last sync
    current_user = cast("dict[Any, Any]", current_user)
    new_patients = view.patient_view(
        current_user, last_sync, scope_query=scope_patient_query
    )
    patients_json = [serialize.serialize_patient(p) for p in new_patients]

    return {"patients": patients_json, "errors": errors}, status_code


class SyncDeletedPatientsBody(CradleBaseModel):
    patient_ids: list[str] = Field(
        ..., description="IDs of the patients currently stored on the device."
    )


class SyncDeletedPatientsResponse(CradleBaseModel):
    deleted_patient_ids: list[str]


# /api/sync/deleted_patients [POST]
@api_sync.post("/deleted_patients", responses={200: SyncDeletedPatientsResponse})
def sync_deleted_patients(body: SyncDeletedPatientsBody):
    """
    Sync Deleted Patients

    Of the patient IDs the device holds, returns those that have been deleted on the
    server and that the user could access, so the device can remove them.
    """
    current_user = user_utils.get_current_user_from_jwt()
    query = crud.db_session.query(DeletedPatientOrm.patient_id).filter(
        DeletedPatientOrm.patient_id.in_(body.patient_ids)
    )
    query = scope_deleted_patient_query(
        query, DeletedPatientOrm.patient_id, cast("dict[Any, Any]", current_user)
    )
    deleted_patient_ids = [patient_id for (patient_id,) in query]
    return {"deleted_patient_ids": deleted_patient_ids}, 200


PATIENT_UNAVAILABLE_FOR_SYNC = "Patient is missing or you do not have access."


class ReadingSyncError(CradleBaseModel):
    reading_id: str
    errors: str


class SyncReadingsResponse(CradleBaseModel):
    readings: list[ReadingResponse]
    errors: list[ReadingSyncError] = Field(default_factory=list)


# /api/sync/readings [POST]
@api_sync.post(
    "/readings", responses={200: SyncReadingsResponse, 207: SyncReadingsResponse}
)
def sync_readings(query: LastSyncQueryParam, body: SyncReadingsBody):
    """Sync Readings"""
    current_user = user_utils.get_current_user_from_jwt()
    can_sync_patient = _patient_sync_checker(current_user)
    errors: list[dict[str, str]] = []
    stale_readings: list[ReadingOrm] = []
    mobile_readings = body.root
    for mobile_reading in mobile_readings:
        if not can_sync_patient(mobile_reading.patient_id):
            errors.append(
                {
                    "reading_id": mobile_reading.id,
                    "errors": PATIENT_UNAVAILABLE_FOR_SYNC,
                }
            )
            continue

        mobile_reading_dict = mobile_reading.model_dump(exclude={"base"})
        server_reading = crud.read(ReadingOrm, id=mobile_reading.id)
        if server_reading is not None:
            if server_reading.patient_id != mobile_reading.patient_id:
                errors.append(
                    {
                        "reading_id": mobile_reading.id,
                        "errors": "This reading cannot be synced for this patient.",
                    }
                )
                continue
            if mobile_reading.base is None:
                crud.update(
                    ReadingOrm,
                    {
                        "date_retest_needed": mobile_reading_dict.get(
                            "date_retest_needed"
                        )
                    },
                    id=mobile_reading.id,
                )
            elif mobile_reading.base == server_reading.last_edited:
                server_reading.date_retest_needed = mobile_reading.date_retest_needed
                apply_reading_edit(server_reading, mobile_reading)
            else:
                # Edited on the server since the device downloaded it; the server wins.
                stale_readings.append(server_reading)
        else:
            mobile_reading_dict["user_id"] = current_user["id"]
            reading = orm_serializer.unmarshal(ReadingOrm, mobile_reading_dict)
            invariant.resolve_reading_invariants(reading)
            crud.create(reading, refresh=True)

    # Read all readings that have been created or updated since last sync
    last_sync = query.since
    new_readings = view.reading_view(
        cast("dict[Any, Any]", current_user), last_sync, scope_query=scope_patient_query
    )
    # So devices with a rejected edit always get the server copy back.
    returned_ids = {reading.id for reading, _ in new_readings}
    new_readings = list(new_readings) + [
        (reading, reading.urine_tests)
        for reading in stale_readings
        if reading.id not in returned_ids
    ]

    response = {
        "readings": [serialize.serialize_reading(r) for r in new_readings],
    }
    if errors:
        return {**response, "errors": errors}, 207
    return response, 200


class ReferralSyncError(CradleBaseModel):
    referral_id: str
    errors: str


class SyncReferralsResponse(CradleBaseModel):
    referrals: list[ReferralResponse]
    errors: list[ReferralSyncError] = Field(default_factory=list)


# /api/sync/referrals [POST]
@api_sync.post(
    "/referrals", responses={200: SyncReferralsResponse, 207: SyncReferralsResponse}
)
def sync_referrals(query: LastSyncQueryParam, body: SyncReferralsBody):
    """Sync Referrals"""
    current_user = user_utils.get_current_user_from_jwt()
    can_sync_patient = _patient_sync_checker(current_user)
    can_create_referral = can_perform_referral_action(
        current_user, ReferralAction.CREATE
    )
    errors: list[dict[str, str]] = []
    mobile_referrals = body.root
    for mobile_referral in mobile_referrals:
        if not can_create_referral:
            errors.append(
                {
                    "referral_id": mobile_referral.id,
                    "errors": "You do not have permission to sync referrals.",
                }
            )
            continue
        if not can_sync_patient(mobile_referral.patient_id):
            errors.append(
                {
                    "referral_id": mobile_referral.id,
                    "errors": PATIENT_UNAVAILABLE_FOR_SYNC,
                }
            )
            continue

        if crud.read(ReferralOrm, id=mobile_referral.id):
            # currently, for referrals that exist in server already we will skip them
            continue
        mobile_referral_dict = mobile_referral.model_dump()
        mobile_referral_dict["user_id"] = current_user["id"]

        referral = orm_serializer.unmarshal(ReferralOrm, mobile_referral_dict)
        crud.create(referral, refresh=True)

    # Read all referrals that have been created or updated since last sync
    last_sync = query.since
    new_referrals = view.referral_view(
        cast("dict[Any, Any]", current_user), last_sync, scope_query=scope_patient_query
    )

    response = {
        "referrals": [
            serialize.serialize_referral_or_assessment(r) for r in new_referrals
        ],
    }
    if errors:
        return {**response, "errors": errors}, 207
    return response, 200


class SyncAssessmentsResponse(CradleBaseModel):
    assessments: list[AssessmentResponse]


# /api/sync/assessments [POST]
@api_sync.post("/assessments", responses={200: SyncAssessmentsResponse})
def sync_assessments(query: LastSyncQueryParam):
    """Sync Assessments"""
    last_sync = query.since

    # Read all assessments that have been updated since last sync
    current_user = user_utils.get_current_user_from_jwt()
    new_assessments = view.assessment_view(
        cast("dict[Any, Any]", current_user), last_sync, scope_query=scope_patient_query
    )

    return {
        "assessments": [
            serialize.serialize_referral_or_assessment(a) for a in new_assessments
        ],
    }, 200


class SyncWorkflowTemplatesResponse(CradleBaseModel):
    workflow_templates: list[WorkflowTemplateModel]


@api_sync.post("/workflow_templates", responses={200: SyncWorkflowTemplatesResponse})
def sync_workflow_templates(query: LastSyncQueryParam):
    """Sync Workflow Templates"""
    allow_any_authenticated_user()
    last_sync = query.since

    new_workflow_templates = crud.read_workflow_templates(
        is_archived=False, last_edited=last_sync
    )

    workflow_template_dicts = [
        orm_serializer.marshal(workflow_template, shallow=False)
        for workflow_template in new_workflow_templates
    ]
    for workflow_template_dict in workflow_template_dicts:
        _resolve_workflow_template_text(workflow_template_dict, "English")

    return {"workflow_templates": workflow_template_dicts}, 200


class SyncWorkflowInstancesResponse(CradleBaseModel):
    workflow_instances: list[WorkflowInstanceModel]


@api_sync.post("/workflow_instances", responses={200: SyncWorkflowInstancesResponse})
def sync_workflow_instances(query: LastSyncQueryParam, body: SyncWorkflowInstancesBody):
    """Sync Workflow Instances"""
    last_sync = query.since
    status_code = 200
    errors: list[dict] = list()
    current_user = user_utils.get_current_user_from_jwt()

    mobile_workflow_instances = body.root
    for mobile_workflow_instance in mobile_workflow_instances:
        error = _sync_workflow_instance(current_user, mobile_workflow_instance)
        if error is not None:
            errors.append(
                {
                    "workflow_instance_id": mobile_workflow_instance.id,
                    "errors": error,
                }
            )
            status_code = 207

    visible_patients = view.patient_list_view(
        cast("dict[Any, Any]", current_user), scope_query=scope_patient_query
    )
    visible_patient_ids = {patient.id for patient in visible_patients}
    new_workflow_instances = [
        workflow_instance
        for workflow_instance in WorkflowService.get_workflow_instances(
            last_edited=last_sync
        )
        if workflow_instance.patient_id in visible_patient_ids
    ]

    return {
        "workflow_instances": [
            workflow_instance.model_dump()
            for workflow_instance in new_workflow_instances
        ],
        "errors": errors,
    }, status_code


def _patient_sync_checker(current_user: UserDict) -> Callable[[str], bool]:
    @cache
    def can_sync_patient(patient_id: str) -> bool:
        return crud.read(PatientOrm, id=patient_id) is not None and can_access_patient(
            current_user, patient_id
        )

    return can_sync_patient


def _sync_workflow_instance(
    current_user: UserDict, mobile_workflow_instance: SyncWorkflowInstanceRequest
) -> Optional[str]:
    patient_id = mobile_workflow_instance.patient_id
    if patient_id is None or crud.read(PatientOrm, id=patient_id) is None:
        return PATIENT_NOT_FOUND_MSG.format(patient_id)
    if not can_access_patient(current_user, patient_id):
        return "Not authorized to sync this patient."
    try:
        save_workflow_sync(mobile_workflow_instance, patient_id)
    except Exception as err:
        crud.db_session.rollback()
        return str(err)
    return None


ERROR_MESSAGES = {
    "conflict": "Pregnancy conflicts with existing records.",
    "invalid": "Value is invalid.",
}


def _to_string(field, errors):
    """Format a marshmallow ValidationError message as a JSON-like string."""
    return "{'" + field + "': ['" + ERROR_MESSAGES[errors] + "']}"
