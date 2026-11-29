import re
from contextlib import ExitStack, contextmanager
from typing import Iterator

from sqlalchemy import or_, text

from common.commonUtil import get_current_time
from config import db
from models import PatientOrm

MAX_PATIENT_NUMBER_LENGTH = 50
_LOCK_NAME = "cradle_patient_number"
_SUFFIX = re.compile(r"^(.*)\((\d+)\)$")


class PatientNumberTooLongError(ValueError):
    pass


@contextmanager
def _patient_number_lock(timeout_seconds: int = 30) -> Iterator[None]:
    # Held on its own connection so it is released only after the caller commits.
    with db.engine.connect() as conn:
        acquired = conn.execute(
            text("SELECT GET_LOCK(:name, :timeout)"),
            {"name": _LOCK_NAME, "timeout": timeout_seconds},
        ).scalar()
        if acquired != 1:
            raise TimeoutError("Timed out waiting to assign a patient number.")
        try:
            yield
        finally:
            conn.execute(text("SELECT RELEASE_LOCK(:name)"), {"name": _LOCK_NAME})


def _normalize(patient_number: str) -> str:
    # Matches MySQL's default collation: case-insensitive, trailing spaces ignored.
    return patient_number.rstrip().casefold()


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class PatientNumberAssigner:
    """
    Gives new patients a unique patient number by adding a "(N)" suffix when the
    number is already used. Keep it open until the new patients are committed.
    """

    def __enter__(self) -> "PatientNumberAssigner":
        self._stack = ExitStack()
        self._locked = False
        self._taken: set[str] = set()
        return self

    def __exit__(self, *exc_info) -> None:
        self.release()

    def release(self) -> None:
        self._stack.close()
        self._locked = False

    def assign(self, patient: PatientOrm) -> None:
        if not patient.patient_number or not patient.patient_number.strip():
            return
        patient_number = patient.patient_number.strip()
        if not self._locked:
            self._stack.enter_context(_patient_number_lock())
            self._locked = True
        number = self._next_free(patient_number)
        if number != patient.patient_number:
            patient.patient_number = number
            # So the device that uploaded the patient downloads the new number.
            patient.last_edited = get_current_time()

    def _next_free(self, patient_number: str) -> str:
        match = _SUFFIX.match(patient_number)
        base = (match.group(1) if match else patient_number).rstrip()

        # A locking read sees rows committed after this transaction's snapshot.
        rows = (
            db.session.query(PatientOrm.patient_number)
            .filter(
                or_(
                    PatientOrm.patient_number == patient_number,
                    PatientOrm.patient_number == base,
                    PatientOrm.patient_number.like(
                        f"{_escape_like(base)}(%)", escape="\\"
                    ),
                )
            )
            .with_for_update(read=True)
        )
        existing = {_normalize(number) for (number,) in rows if number} | self._taken

        if _normalize(patient_number) not in existing:
            self._taken.add(_normalize(patient_number))
            return patient_number

        normalized_base = _normalize(base)
        highest = 0
        for number in existing:
            suffix_match = _SUFFIX.match(number)
            if suffix_match and suffix_match.group(1).rstrip() == normalized_base:
                highest = max(highest, int(suffix_match.group(2)))

        candidate = f"{base}({highest + 1})"
        if len(candidate) > MAX_PATIENT_NUMBER_LENGTH:
            raise PatientNumberTooLongError(
                f"Patient number {patient_number!r} is already used, and adding a "
                f"suffix would make it longer than {MAX_PATIENT_NUMBER_LENGTH} "
                "characters."
            )
        self._taken.add(_normalize(candidate))
        return candidate
