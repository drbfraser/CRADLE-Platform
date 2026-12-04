"""
Expected types for workflow variables: catalogue tags plus path-based inference.

Used during rule evaluation to coerce values to stable JsonLogic-friendly types.
"""

from __future__ import annotations

from enums import WorkflowVariableTypeEnum
from service.workflow.datasourcing.builtin_variable_catalogue import (
    WORKFLOW_VARIABLE_CATALOGUE,
)
from service.workflow.datasourcing.data_sourcing import (
    WORKFLOW_VARIABLE_NAMESPACE,
    VariablePath,
)

T = WorkflowVariableTypeEnum

BUILTIN_VARIABLE_TYPE_MAP: dict[str, WorkflowVariableTypeEnum] = {
    definition["tag"]: definition["variable_type"]
    for definition in WORKFLOW_VARIABLE_CATALOGUE
}

COLLECTION_NAMESPACES = frozenset(
    {
        "vitals",
        "pregnancies",
        "referrals",
        "assessments",
        "medical_records",
        "drug_records",
        "forms",
        "all_wf",
    }
)

# wf.info.* metadata (workflow_instance marshaled fields).
_WF_INFO_FIELD_TYPES: dict[str, WorkflowVariableTypeEnum] = {
    "start_date": T.DATE,
    "completion_date": T.DATE,
    "last_edited": T.DATE,
    "current_step_id": T.STRING,
    "status": T.STRING,
    "name": T.STRING,
    "description": T.STRING,
    "id": T.STRING,
    "workflow_template_id": T.STRING,
    "patient_id": T.STRING,
}

# vitals / reading dict leaves (marshaled ORM).
_VITAL_FIELDS: dict[str, WorkflowVariableTypeEnum] = {
    "systolic_blood_pressure": T.INTEGER,
    "diastolic_blood_pressure": T.INTEGER,
    "heart_rate": T.INTEGER,
    "date_taken": T.DATE,
    "last_edited": T.DATE,
    "is_flagged_for_follow_up": T.BOOLEAN,
    "traffic_color": T.STRING,
    "traffic_arrow": T.STRING,
}

_URINE_FIELDS: dict[str, WorkflowVariableTypeEnum] = {
    "leukocytes": T.STRING,
    "nitrites": T.STRING,
    "glucose": T.STRING,
    "protein": T.STRING,
    "blood": T.STRING,
}

_PREGNANCY_FIELDS: dict[str, WorkflowVariableTypeEnum] = {
    "id": T.INTEGER,
    "start_date": T.DATE,
    "end_date": T.DATE,
    "outcome": T.STRING,
    "last_edited": T.DATE,
    "patient_id": T.STRING,
    "gestational_age_weeks": T.INTEGER,
}

_REFERRAL_FIELDS: dict[str, WorkflowVariableTypeEnum] = {
    "date_referred": T.DATE,
    "is_assessed": T.BOOLEAN,
    "is_cancelled": T.BOOLEAN,
    "not_attended": T.BOOLEAN,
    "health_facility_name": T.STRING,
    "comment": T.STRING,
}

_ASSESSMENT_FIELDS = {
    "follow_up_needed": T.BOOLEAN,
    "date_assessed": T.DATE,
    "diagnosis": T.STRING,
}

_MEDICAL_RECORD_FIELDS = {
    "medical_history": T.STRING,
    "date_created": T.DATE,
}

_DRUG_RECORD_FIELDS = {
    "drug_history": T.STRING,
    "date_created": T.DATE,
}

# all_wf: marshaled workflow_instance (shallow).
_ALL_WF_FIELDS: dict[str, WorkflowVariableTypeEnum] = {
    "start_date": T.DATE,
    "completion_date": T.DATE,
    "last_edited": T.DATE,
    "status": T.STRING,
    "name": T.STRING,
    "description": T.STRING,
    "id": T.STRING,
    "workflow_template_id": T.STRING,
    "patient_id": T.STRING,
    "current_step_id": T.STRING,
}


def _infer_from_field_path(
    namespace: str, field_path: list[str]
) -> WorkflowVariableTypeEnum | None:
    """Infer the variable type from a namespace and field path, returning None if unknown."""
    if not field_path:
        return None

    if namespace == "reading":
        if field_path[0] == "urine_test" and len(field_path) >= 2:
            return _URINE_FIELDS.get(field_path[-1])
        return _VITAL_FIELDS.get(field_path[-1])

    if (
        namespace == WORKFLOW_VARIABLE_NAMESPACE
        and field_path[0] == "info"
        and len(field_path) >= 2
    ):
        key = field_path[-1]
        return _WF_INFO_FIELD_TYPES.get(key)

    if namespace == "vitals":
        if field_path[0] == "urine_test" and len(field_path) >= 2:
            return _URINE_FIELDS.get(field_path[-1])
        return _VITAL_FIELDS.get(field_path[-1])

    if namespace == "pregnancies":
        return _PREGNANCY_FIELDS.get(field_path[-1])

    if namespace == "pregnancy":
        return _PREGNANCY_FIELDS.get(field_path[-1])

    if namespace == "referrals":
        return _REFERRAL_FIELDS.get(field_path[-1])

    if namespace == "all_wf":
        return _ALL_WF_FIELDS.get(field_path[-1])

    if namespace == "assessments":
        return _ASSESSMENT_FIELDS.get(field_path[-1])

    if namespace == "medical_records":
        return _MEDICAL_RECORD_FIELDS.get(field_path[-1])

    if namespace == "drug_records":
        return _DRUG_RECORD_FIELDS.get(field_path[-1])

    if namespace in ("forms"):
        # Phase 4 placeholders; extend when resolvers return stable shapes.
        return None

    return None


def infer_expected_type_from_tag(tag: str) -> WorkflowVariableTypeEnum | None:
    """
    Infer a catalogue type from variable syntax when a row is not in the DB map.

    Handles collection size, ``wf.info.*``, and common collection field leaves.
    """
    vp = VariablePath.from_string(tag)
    if vp is None:
        return None

    if vp.namespace in COLLECTION_NAMESPACES:
        if vp.collection_index is None and vp.field_path == ["size"]:
            return T.INTEGER
        return _infer_from_field_path(vp.namespace, vp.field_path)

    if (
        vp.namespace == WORKFLOW_VARIABLE_NAMESPACE
        and vp.collection_index is None
        and vp.field_path
        and vp.field_path[0] != "info"
    ):
        # Dynamic wf.<field_tag> — JSON values may be any; skip coercion.
        return None

    return _infer_from_field_path(vp.namespace, vp.field_path)


def get_expected_type_for_variable(tag: str) -> WorkflowVariableTypeEnum | None:
    """
    Return the expected type for a variable tag, or None if coercion should be skipped.

    Order: shared built-in catalogue map, then path inference.
    """
    direct = BUILTIN_VARIABLE_TYPE_MAP.get(tag)
    if direct is not None:
        return direct
    return infer_expected_type_from_tag(tag)


def register_builtin_variable_type(
    tag: str, variable_type: WorkflowVariableTypeEnum
) -> None:
    """Register or override a type (primarily for tests)."""
    BUILTIN_VARIABLE_TYPE_MAP[tag] = variable_type
