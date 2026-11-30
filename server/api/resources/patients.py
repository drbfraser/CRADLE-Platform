from datetime import date
from typing import Any, Optional, cast

from flask import Response, abort
from flask_openapi3.blueprint import APIBlueprint
from flask_openapi3.models.tag import Tag
from pydantic import Field, RootModel

import data.db_operations as crud
from api.authorization import (
    allow_any_authenticated_user,
    require_patient_access,
    require_role,
    scope_patient_query,
)
from common import form_utils, user_utils
from common.api_utils import (
    PageLimitFilterQueryParams,
    PatientIdPath,
    SearchFilterQueryParams,
)
from common.commonUtil import get_current_time
from common.patient_utils import PATIENT_ID_DELETED_MSG, assign_patient_id
from config import db
from data import orm_serializer
from enums import RoleEnum, TrafficLightEnum
from models import (
    AssessmentOrm,
    DeletedPatientOrm,
    DeletedPatientUserOrm,
    FormTemplateOrmV2,
    PatientOrm,
    PregnancyOrm,
    ReferralOrm,
    UserOrm,
)
from service import assoc, invariant, serialize, statsCalculation, view
from service.patient_number import PatientNumberAssigner, PatientNumberTooLongError
from validation import CradleBaseModel
from validation.forms import FormList
from validation.patients import (
    CreatePatientRequest,
    PatientModel,
    PatientWithRecordsResponse,
    UpdatePatientRequestBody,
)
from validation.pregnancies import PregnancyResponse
from validation.readings import ReadingList
from validation.referrals import ReferralList
from validation.stats import PatientStats

patient_not_found_message = "Patient with ID: ({}) not found."
FORM_NAME_DEFAULT = "Unknown Form"

# /api/patients
api_patients = APIBlueprint(
    name="patients",
    import_name=__name__,
    url_prefix="/patients",
    abp_tags=[Tag(name="Patients", description="")],
    abp_security=[{"jwt": []}],
)


class PatientTableEntry(CradleBaseModel):
    """
    Subset of Patient data + `traffic_light_status` and `date_taken` of most recent Reading
    """

    id: str
    patient_number: Optional[str] = None
    name: str
    village_number: str
    traffic_light_status: TrafficLightEnum
    date_taken: str


class PatientTableEntryList(RootModel):
    root: list[PatientTableEntry]


# /api/patients [GET]
@api_patients.get("", responses={200: PatientTableEntryList})
def get_all_unarchived_patients(query: SearchFilterQueryParams):
    """
    Get all Unarchived Patients
    Returns all UNARCHIVED Patients associated with the current user.
    """
    current_user = user_utils.get_current_user_from_jwt()
    current_user = cast("dict[Any, Any]", current_user)
    params = query.model_dump(by_alias=True)
    patients = view.patient_list_view(
        current_user, scope_query=scope_patient_query, **params
    )
    return serialize.serialize_patient_list(patients)


# /api/patients [POST]
@api_patients.post("", responses={201: PatientWithRecordsResponse})
def create_patient(body: CreatePatientRequest):
    """Create New Patient"""
    allow_any_authenticated_user()
    current_user = user_utils.get_current_user_from_jwt()
    new_patient = body.model_dump()
    for reading in new_patient["readings"]:
        reading["user_id"] = current_user["id"]
    for referral in new_patient["referrals"]:
        referral["user_id"] = current_user["id"]
    assign_patient_id(new_patient)
    # IDs of deleted patients can't be reused, so devices holding the old patient
    # can't confuse it with a new one.
    if crud.read(DeletedPatientOrm, patient_id=new_patient["id"]) is not None:
        return abort(409, description=PATIENT_ID_DELETED_MSG.format(new_patient["id"]))
    patient = orm_serializer.unmarshal(PatientOrm, new_patient)

    with PatientNumberAssigner() as patient_numbers:
        try:
            patient_numbers.assign(patient)
        except PatientNumberTooLongError as err:
            return abort(409, description=str(err))

        # Resolve invariants and set the creation timestamp for the patient ensuring
        # that both the created and last_edited fields have the exact same value.
        invariant.resolve_reading_invariants(patient)
        creation_time = get_current_time()
        patient.date_created = creation_time
        patient.last_edited = creation_time
        patient.is_archived = False

        crud.create(patient, refresh=True)

    # Associate the patient with the user who created them
    current_user_orm = crud.read(UserOrm, id=current_user["id"])
    assoc.associate_by_user_role(patient, current_user_orm)

    # If the patient has any referrals, associate the patient with the facilities they were referred to
    for referral in patient.referrals:
        if not assoc.has_association(patient, referral.health_facility):
            assoc.associate(patient, facility=referral.health_facility)
            # The associate function performs a database commit, since this will
            # wipe out the patient we want to return we must refresh it.
            crud.db_session.refresh(patient)

    # Return the patient with its nested readings, referrals, and assessments. Mobile
    # saves the readings from this response locally after uploading a new patient.
    return orm_serializer.marshal(patient), 201


# /api/patients/<string:patient_id> [GET]
@api_patients.get("/<string:patient_id>", responses={200: PatientWithRecordsResponse})
def get_patient(path: PatientIdPath):
    """
    Get Patient
    Gets Patient by their ID.
    Returns Patient info with nested Readings, Referrals, and Assessments.
    """
    require_patient_access(path.patient_id)
    patient = crud.read_patients(path.patient_id)
    if patient is None:
        return abort(404, description=patient_not_found_message.format(path.patient_id))

    readings = crud.read_readings(path.patient_id)
    referrals = crud.read_referrals_or_assessments(ReferralOrm, path.patient_id)
    assessments = crud.read_referrals_or_assessments(AssessmentOrm, path.patient_id)

    return serialize.serialize_patient(patient, readings, referrals, assessments)


# /api/patients/<string:patient_id>/info [GET]
@api_patients.get("/<string:patient_id>/info", responses={200: PatientModel})
def get_patient_info(path: PatientIdPath):
    """Get Patient Info"""
    patient = crud.read(PatientOrm, id=path.patient_id)
    if not patient:
        return abort(404, description=patient_not_found_message.format(path.patient_id))
    require_patient_access(path.patient_id)
    return orm_serializer.marshal(patient, shallow=True)


# /api/patients/<string:patient_id>/info [PUT]
@api_patients.put("/<string:patient_id>/info", responses={201: PatientModel})
def update_patient_info(path: PatientIdPath, body: UpdatePatientRequestBody):
    """Update Patient Info"""
    require_patient_access(path.patient_id)
    update_patient = body.model_dump(exclude_unset=True)
    base = body.base
    if base:
        patient = crud.read(PatientOrm, id=path.patient_id)
        if patient is None:
            return abort(
                404, description=patient_not_found_message.format(path.patient_id)
            )
        last_edited = patient.last_edited
        if base != last_edited:
            return abort(409, description="Unable to merge changes, conflict detected")

    update_patient.pop("base", None)

    existing_patient = crud.read(PatientOrm, id=path.patient_id)
    if existing_patient is None:
        return abort(404, description=patient_not_found_message.format(path.patient_id))

    renamed = False
    with PatientNumberAssigner() as patient_numbers:
        if "patient_number" in update_patient:
            try:
                number = patient_numbers.next_free_on_edit(
                    path.patient_id,
                    existing_patient.patient_number,
                    update_patient["patient_number"],
                )
            except PatientNumberTooLongError as err:
                return abort(409, description=str(err))
            renamed = number != update_patient["patient_number"]
            update_patient["patient_number"] = number

        crud.update(PatientOrm, update_patient, id=path.patient_id)
    patient = crud.read(PatientOrm, id=path.patient_id)
    if patient is None:
        return abort(404, description=patient_not_found_message.format(path.patient_id))

    # Update the patient's last_edited timestamp only if there was no `base` field
    # in the request JSON. If there was then that means that this edit happened some
    # time in the past and is just being synced. In this case we want to keep the
    # `last_edited` value which is present in the request, unless the server changed
    # the patient number, which the device that sent it has to download.
    if not base or renamed:
        patient.last_edited = get_current_time()
        crud.db_session.commit()
        crud.db_session.refresh(patient)  # Need to refresh the patient after commit

    return orm_serializer.marshal(patient)


# /api/patients/<string:patient_id>/stats [GET]
@api_patients.get("/<string:patient_id>/stats", responses={200: PatientStats})
def get_patient_stats(path: PatientIdPath):
    """Get Patient Stats"""
    require_patient_access(path.patient_id)
    patient = crud.read(PatientOrm, id=path.patient_id)
    if patient is None:
        return abort(404, description=patient_not_found_message.format(path.patient_id))

    today = date.today()
    current_year = today.year
    current_month = today.month

    # getting all systolic_blood_pressure readings for each month
    bp_systolic = statsCalculation.get_stats_data(
        "systolic_blood_pressure",
        patient.readings,
        current_year,
        current_month,
    )

    # getting all bpDiastolic readings for each month
    bp_diastolic = statsCalculation.get_stats_data(
        "diastolic_blood_pressure",
        patient.readings,
        current_year,
        current_month,
    )

    # getting all heart rate readings for each month
    heart_rate = statsCalculation.get_stats_data(
        "heart_rate",
        patient.readings,
        current_year,
        current_month,
    )

    # getting all bpSystolic readings for each month dated from 12 months before the current month
    bp_systolic_last_twelve_months = statsCalculation.get_stats_data(
        "bp_systolic_last_twelve_months",
        patient.readings,
        current_year,
        current_month,
        True,
    )

    # getting all bpDiastolic readings for each month dated from 12 months before the current month
    bp_diastolic_last_twelve_months = statsCalculation.get_stats_data(
        "bp_diastolic_last_twelve_months",
        patient.readings,
        current_year,
        current_month,
        True,
    )

    # getting all heart rate readings for each month dated from 12 months before the current month
    heart_rate_last_twelve_months = statsCalculation.get_stats_data(
        "heart_rate_last_twelve_months",
        patient.readings,
        current_year,
        current_month,
        True,
    )

    # getting all traffic lights from day 1 for this patient
    traffic_light_statuses = statsCalculation.get_stats_data(
        "traffic_light_status",
        patient.readings,
        current_year,
        current_month,
    )

    # putting data into one object now
    data = {
        "bp_systolic_readings_monthly": bp_systolic,
        "bp_diastolic_readings_monthly": bp_diastolic,
        "heart_rate_readings_monthly": heart_rate,
        "bp_systolic_readings_last_twelve_months": bp_systolic_last_twelve_months,
        "bp_diastolic_readings_last_twelve_months": bp_diastolic_last_twelve_months,
        "heart_rate_readings_last_twelve_months": heart_rate_last_twelve_months,
        "traffic_light_counts_from_day_1": {
            "green": traffic_light_statuses[0],
            "yellow_up": traffic_light_statuses[1],
            "yellow_down": traffic_light_statuses[2],
            "red_up": traffic_light_statuses[3],
            "red_down": traffic_light_statuses[4],
        },
        "current_month": current_month,
    }
    return data


# /api/patients/<string:patient_id>/readings
@api_patients.get("/<string:patient_id>/readings", responses={200: ReadingList})
def get_patient_readings(path: PatientIdPath):
    """Get Patient's Readings"""
    require_patient_access(path.patient_id)
    patient = crud.read(PatientOrm, id=path.patient_id)
    if patient is None:
        return abort(404, description=patient_not_found_message.format(path.patient_id))
    return [orm_serializer.marshal(r) for r in patient.readings]


# /api/patients/<string:patient_id>/most_recent_reading [GET]
@api_patients.get(
    "/<string:patient_id>/most_recent_reading", responses={200: ReadingList}
)
def get_patient_most_recent_reading(path: PatientIdPath):
    """Get Patient's Most Recent Reading"""
    require_patient_access(path.patient_id)
    patient = crud.read(PatientOrm, id=path.patient_id)
    if patient is None:
        return abort(404, description=patient_not_found_message.format(path.patient_id))
    readings = [orm_serializer.marshal(r) for r in patient.readings]
    if len(readings) == 0:
        return []

    sorted_readings = sorted(
        readings,
        key=lambda r: r["date_taken"],
        reverse=True,
    )

    # Why does this return a list with a single item and not just the item itself?
    return [sorted_readings[0]]


# /api/patients/<string:patient_id>/referrals [GET]
@api_patients.get("/<string:patient_id>/referrals", responses={200: ReferralList})
def get_patient_referrals(path: PatientIdPath):
    """Get Patient's Referrals"""
    require_patient_access(path.patient_id)
    patient = crud.read(PatientOrm, id=path.patient_id)
    if patient is None:
        return abort(404, description=patient_not_found_message.format(path.patient_id))
    return [orm_serializer.marshal(ref) for ref in patient.referrals]


# /api/patients/<string:patient_id>/forms [GET]
@api_patients.get("/<string:patient_id>/forms", responses={200: FormList})
def get_patient_forms(path: PatientIdPath):
    """Get Patient's Forms"""
    require_patient_access(path.patient_id)
    patient = crud.read(PatientOrm, id=path.patient_id)
    if patient is None:
        return abort(404, description=patient_not_found_message.format(path.patient_id))
    return [orm_serializer.marshal(form, True) for form in patient.forms]


class PatientPregnancySummary(CradleBaseModel):
    is_pregnant: bool
    past_pregnancies: list[PregnancyResponse]


# /api/patients/<string:patient_id>/pregnancy_summary [GET]
@api_patients.get(
    "/<string:patient_id>/pregnancy_summary", responses={200: PatientPregnancySummary}
)
def get_patient_pregnancy_summary(path: PatientIdPath):
    """Get Patient Summary"""
    require_patient_access(path.patient_id)
    pregnancies = crud.read_medical_records(
        PregnancyOrm, path.patient_id, direction="DESC"
    )
    return orm_serializer.marshal_patient_pregnancy_summary(pregnancies)


class MedicalHistory(CradleBaseModel):
    drug_history: str
    drug_history_id: int
    medical_history: str
    medical_history_id: int


# /api/patients/<string:patient_id>/medical_history [GET]
@api_patients.get(
    "/<string:patient_id>/medical_history", responses={200: MedicalHistory}
)
def get_patient_medical_history(path: PatientIdPath):
    """Get Patient Medical History"""
    require_patient_access(path.patient_id)
    medical = crud.read_patient_current_medical_record(path.patient_id, False)
    drug = crud.read_patient_current_medical_record(path.patient_id, True)
    return orm_serializer.marshal_patient_medical_history(medical=medical, drug=drug)


class PatientTimelineItem(CradleBaseModel):
    title: str
    information: str
    date: int


class PatientTimeline(RootModel):
    root: list[PatientTimelineItem]


# /api/patients/<string:patient_id>/timeline [GET]
@api_patients.get("/<string:patient_id>/timeline", responses={200: PatientTimeline})
def get_patient_timeline(path: PatientIdPath, query: PageLimitFilterQueryParams):
    """Get Patient Timeline"""
    require_patient_access(path.patient_id)
    params = query.model_dump()
    records = crud.read_patient_timeline(path.patient_id, **params)
    return [serialize.serialize_patient_timeline(r) for r in records]


class GetAllRecordsForPatientQueryParams(CradleBaseModel):
    assessments: bool = Field(
        True, description="If true, assessments will be included."
    )
    readings: bool = Field(True, description="If true, readings will be included.")
    referrals: bool = Field(True, description="If true, referrals will be included.")
    forms: bool = Field(True, description="If true, forms will be included.")


# /api/patients/<string:patient_id>/get_all_records [GET]
@api_patients.get("/<string:patient_id>/get_all_records")
def get_all_records_for_patient(
    path: PatientIdPath, query: GetAllRecordsForPatientQueryParams
):
    """Get All Records for Patient (organized by type)"""
    require_patient_access(path.patient_id)
    params = query.model_dump()
    records = crud.read_patient_all_records(path.patient_id, **params)

    # Organize records by type
    organized_records = {
        "readings": [],
        "referrals": [],
        "assessments": [],
        "forms": [],
    }

    for record in records:
        marshalled = orm_serializer.marshal_with_type(record)
        record_type = marshalled.pop("type")

        if record_type == "reading":
            organized_records["readings"].append(marshalled)
        elif record_type == "referral":
            organized_records["referrals"].append(marshalled)
        elif record_type == "assessment":
            organized_records["assessments"].append(marshalled)
        elif record_type == "form":
            template: FormTemplateOrmV2 = crud.read(
                FormTemplateOrmV2, id=marshalled.get("form_template_id")
            )
            if template and template.classification:
                marshalled["name"] = form_utils.resolve_string_text(
                    template.classification.name_string_id, "English"
                )
            else:
                marshalled["name"] = FORM_NAME_DEFAULT
            organized_records["forms"].append(marshalled)

    return organized_records


class AdminPatientListItem(CradleBaseModel):
    id: str
    patient_number: Optional[str] = None
    is_archived: bool
    name: str


class AdminPatientList(RootModel):
    root: list[AdminPatientListItem]


class GetAllPatientsAdminQuery(SearchFilterQueryParams):
    include_archived: Optional[bool] = Field(True, alias="includeArchived")
    limit: Optional[int] = None


# /api/patients/admin
@api_patients.get("/admin", responses={200: AdminPatientList})
def get_all_patients_admin(query: GetAllPatientsAdminQuery):
    """
    Get All Patients (Admin)
    Gets ALL patients, including archived, regardless of association with
    current user. For admin use.
    """
    require_role(RoleEnum.ADMIN)
    current_user = user_utils.get_current_user_from_jwt()
    current_user = cast("dict[Any, Any]", current_user)
    params = query.model_dump()
    patients = view.admin_patient_view(current_user, **params)
    return serialize.serialize_patients_admin(patients)


class ArchivePatientQuery(CradleBaseModel):
    archive: Optional[bool] = True


# /api/patients/<string:patient_id>/archive
@api_patients.put("/<string:patient_id>/archive")
def archive_patient(path: PatientIdPath, query: ArchivePatientQuery):
    """Archive / Unarchive Patient"""
    require_role(RoleEnum.ADMIN)
    patient = crud.read(PatientOrm, id=path.patient_id)
    if patient is None:
        return abort(404, description=patient_not_found_message.format(path.patient_id))
    patient.is_archived = bool(query.archive)
    db.session.commit()
    return Response(status=200)


# /api/patients/<string:patient_id>
@api_patients.delete("/<string:patient_id>")
def delete_patient(path: PatientIdPath):
    """Delete Patient"""
    require_role(RoleEnum.ADMIN)
    patient = crud.read(PatientOrm, id=path.patient_id)
    if patient is None:
        return abort(404, description=patient_not_found_message.format(path.patient_id))

    # Record the deletion so sync can tell mobile devices to remove this patient.
    # Not committed on its own: crud.delete() below commits both changes together.
    current_user = user_utils.get_current_user_from_jwt()
    crud.merge(
        DeletedPatientOrm(
            patient_id=patient.id,
            deleted_at=get_current_time(),
            deleted_by=current_user["id"],
        ),
        autocommit=False,
    )

    # Associations are deleted with the patient, so keep who had access for sync.
    associated_user_ids = {
        association.user_id
        for association in patient.associations
        if association.user_id is not None
    }
    for user_id in associated_user_ids:
        crud.merge(
            DeletedPatientUserOrm(patient_id=patient.id, user_id=user_id),
            autocommit=False,
        )

    crud.delete(patient)
    return Response(status=200)
