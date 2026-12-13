from typing import Union

from common.commonUtil import get_current_time
from models import ReadingOrm, UrineTestOrm
from service import invariant
from validation.readings import SyncReadingRequest, UpdateReadingRequest


def apply_reading_edit(
    reading: ReadingOrm, edit: Union[UpdateReadingRequest, SyncReadingRequest]
) -> None:
    """Applies the editable fields of `edit` to `reading` and commits."""
    reading.systolic_blood_pressure = edit.systolic_blood_pressure
    reading.diastolic_blood_pressure = edit.diastolic_blood_pressure
    reading.heart_rate = edit.heart_rate
    reading.is_flagged_for_follow_up = edit.is_flagged_for_follow_up
    reading.symptoms = ",".join(edit.symptoms)
    if edit.urine_tests is None:
        reading.urine_tests = None
    elif reading.urine_tests is None:
        reading.urine_tests = UrineTestOrm(**edit.urine_tests.model_dump())
    else:
        for field, value in edit.urine_tests.model_dump().items():
            setattr(reading.urine_tests, field, value)
    reading.last_edited = get_current_time()
    invariant.resolve_reading_invariants(reading)
