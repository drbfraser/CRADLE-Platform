"""Unit tests for form_utils.validate_question_rules and _whole_years_between."""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import patch

import pytest

from common.form_utils import _whole_years_between, validate_question_rules
from enums import QuestionTypeEnum
from tests.common.form_utils.helpers import TEMPLATE_ID, make_question, make_template

AGE_Q_ID = "q-age"
DOB_Q_ID = "q-dob"


def ts(year: int, month: int, day: int) -> int:
    return int(datetime(year, month, day, tzinfo=timezone.utc).timestamp())


NOW = ts(2026, 6, 15)

AGE_RULE = {
    "type": "AGE_MATCHES_DATE",
    "other_user_question_id": "patient_dob",
    "tolerance": 0,
    "message": "Age does not match date of birth",
}


def make_age_dob_template(rule: dict | None = AGE_RULE):
    age_question = make_question(
        AGE_Q_ID,
        QuestionTypeEnum.INTEGER,
        user_question_id="patient_age",
        validation_rules=[rule] if rule else [],
    )
    dob_question = make_question(
        DOB_Q_ID, QuestionTypeEnum.DATE, user_question_id="patient_dob"
    )
    return make_template([age_question, dob_question])


def answers(age: float | None = None, dob: int | None = None) -> dict[str, dict]:
    result = {}
    if age is not None:
        result[AGE_Q_ID] = {"number": age, "comment": None}
    if dob is not None:
        result[DOB_Q_ID] = {"date": str(dob), "comment": None}
    return result


@pytest.fixture
def template_with_rule():
    with patch(
        "common.form_utils.crud.read", return_value=make_age_dob_template()
    ) as mock:
        yield mock


class TestWholeYearsBetween:
    @pytest.mark.parametrize(
        "dob, expected",
        [
            pytest.param(ts(2000, 6, 16), 25, id="day-before-birthday"),
            pytest.param(ts(2000, 6, 15), 26, id="on-birthday"),
            pytest.param(ts(2000, 6, 14), 26, id="day-after-birthday"),
            pytest.param(ts(2026, 6, 14), 0, id="born-yesterday"),
        ],
    )
    def test_completed_years(self, dob, expected):
        assert _whole_years_between(dob, NOW) == expected

    def test_leap_day_birthday(self):
        dob = ts(2004, 2, 29)
        assert _whole_years_between(dob, ts(2025, 2, 28)) == 20
        assert _whole_years_between(dob, ts(2025, 3, 1)) == 21


def test_matching_age_passes(template_with_rule):
    result = validate_question_rules(
        TEMPLATE_ID, answers(age=26, dob=ts(2000, 1, 1)), NOW
    )
    assert result.ok is True


def test_twenty_year_old_born_yesterday_is_rejected(template_with_rule):
    result = validate_question_rules(
        TEMPLATE_ID, answers(age=20, dob=ts(2026, 6, 14)), NOW
    )
    assert result.ok is False
    assert result.code == 422
    assert result.msg == "Age does not match date of birth"


@pytest.mark.parametrize(
    "age, dob",
    [
        pytest.param(None, ts(2000, 1, 1), id="age-missing"),
        pytest.param(26, None, id="dob-missing"),
    ],
)
def test_rule_skipped_when_an_answer_is_missing(template_with_rule, age, dob):
    assert validate_question_rules(TEMPLATE_ID, answers(age, dob), NOW).ok is True


def test_reference_time_is_used_instead_of_now(template_with_rule):
    dob = ts(2000, 6, 16)
    assert validate_question_rules(TEMPLATE_ID, answers(25, dob), NOW).ok is True
    assert (
        validate_question_rules(TEMPLATE_ID, answers(25, dob), ts(2026, 6, 16)).ok
        is False
    )


def test_tolerance_allows_off_by_one():
    template = make_age_dob_template({**AGE_RULE, "tolerance": 1})
    with patch("common.form_utils.crud.read", return_value=template):
        dob = ts(2000, 1, 1)  # expected age 26
        assert validate_question_rules(TEMPLATE_ID, answers(25, dob), NOW).ok is True
        assert validate_question_rules(TEMPLATE_ID, answers(24, dob), NOW).ok is False


def test_default_message_when_rule_has_none():
    rule = {k: v for k, v in AGE_RULE.items() if k != "message"}
    with patch("common.form_utils.crud.read", return_value=make_age_dob_template(rule)):
        result = validate_question_rules(TEMPLATE_ID, answers(20, ts(2026, 6, 14)), NOW)
    assert result.msg == "Age 20 does not match date of birth (expected 0)."


def test_template_without_rules_accepts_anything():
    with patch("common.form_utils.crud.read", return_value=make_age_dob_template(None)):
        result = validate_question_rules(TEMPLATE_ID, answers(20, ts(2026, 6, 14)), NOW)
    assert result.ok is True


def test_rule_pointing_at_missing_question_is_skipped():
    rule = {**AGE_RULE, "other_user_question_id": "does_not_exist"}
    with patch("common.form_utils.crud.read", return_value=make_age_dob_template(rule)):
        result = validate_question_rules(TEMPLATE_ID, answers(20, ts(2026, 6, 14)), NOW)
    assert result.ok is True


def test_unknown_rule_type_fails_closed():
    rule = {**AGE_RULE, "type": "NOT_A_RULE"}
    with patch("common.form_utils.crud.read", return_value=make_age_dob_template(rule)):
        result = validate_question_rules(TEMPLATE_ID, answers(26, ts(2000, 1, 1)), NOW)
    assert result.ok is False
    assert result.code == 422
