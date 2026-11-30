from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import TypeAdapter

from enums import QRelationalEnum, QuestionTypeEnum
from validation.formsV2_models import (
    AnswerType,
    AnswerTypeDate,
    AnswerTypeMCId,
    AnswerTypeNumber,
    AnswerTypeText,
    AnswerValue,
    FormAnswerBase,
    VisibleCondition,
)

if TYPE_CHECKING:
    from models import FormQuestionTemplateOrmV2

VISIBLE_CONDITIONS_ADAPTER = TypeAdapter(list[VisibleCondition])


def is_question_visible(
    question: FormQuestionTemplateOrmV2,
    questions: list[FormQuestionTemplateOrmV2],
    answers: list[FormAnswerBase],
) -> bool:
    """Return whether the answers meet all of the question's visible conditions."""
    conditions = VISIBLE_CONDITIONS_ADAPTER.validate_json(question.visible_condition)
    return all(
        _is_condition_met(condition, questions, answers) for condition in conditions
    )


def _is_condition_met(
    condition: VisibleCondition,
    questions: list[FormQuestionTemplateOrmV2],
    answers: list[FormAnswerBase],
) -> bool:
    parent = next((q for q in questions if q.order == condition.question_index), None)
    if parent is None:
        return False

    parent_answer = next((a for a in answers if a.question_id == parent.id), None)
    if parent_answer is None:
        return False

    actual = parent_answer.answer
    expected = condition.answers

    match parent.question_type:
        case QuestionTypeEnum.MULTIPLE_CHOICE | QuestionTypeEnum.MULTIPLE_SELECT:
            return bool(set(_read_choices(actual)) & set(_read_choices(expected)))
        case QuestionTypeEnum.STRING:
            return _text_matches(
                condition.relation, _read_text(actual), _read_text(expected)
            )
        case (
            QuestionTypeEnum.INTEGER
            | QuestionTypeEnum.DECIMAL
            | QuestionTypeEnum.DATE
            | QuestionTypeEnum.DATETIME
        ):
            return _number_matches(
                condition.relation, _read_number(actual), _read_number(expected)
            )
        case _:
            return False


def _read_choices(value: AnswerValue | AnswerType) -> list[int]:
    return value.mc_id_array if isinstance(value, AnswerTypeMCId) else []


def _read_text(value: AnswerValue | AnswerType) -> str | None:
    return value.text if isinstance(value, AnswerTypeText) else None


def _read_number(value: AnswerValue | AnswerType) -> float | None:
    if isinstance(value, AnswerTypeNumber):
        return value.number
    if isinstance(value, AnswerTypeDate):
        try:
            return float(value.date)
        except ValueError:
            return None
    return None


def _text_matches(relation: str, actual: str | None, expected: str | None) -> bool:
    if not actual or expected is None:
        return False

    match relation:
        case QRelationalEnum.EQUAL_TO:
            return actual == expected
        case QRelationalEnum.LARGER_THAN:
            return expected != "" and actual > expected
        case QRelationalEnum.SMALLER_THAN:
            return expected != "" and actual < expected
        case QRelationalEnum.CONTAINS:
            return expected in actual
        case _:
            return False


def _number_matches(
    relation: str, actual: float | None, expected: float | None
) -> bool:
    if actual is None or expected is None:
        return False

    match relation:
        case QRelationalEnum.EQUAL_TO:
            return actual == expected
        case QRelationalEnum.LARGER_THAN:
            return actual > expected
        case QRelationalEnum.SMALLER_THAN:
            return actual < expected
        case QRelationalEnum.CONTAINS:
            return _format_number(expected) in _format_number(actual)
        case _:
            return False


def _format_number(number: float) -> str:
    return str(int(number)) if number.is_integer() else str(number)
