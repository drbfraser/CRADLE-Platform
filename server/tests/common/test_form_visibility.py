from __future__ import annotations

import pytest

from common.form_visibility import is_question_visible
from enums import QRelationalEnum, QuestionTypeEnum
from tests.common.form_utils.helpers import make_question
from validation.formsV2_models import (
    DateAnswer,
    FormAnswerBase,
    NumberAnswer,
    TextAnswer,
)

PARENT_ID = "q-parent"
CHILD_ID = "q-child"


def make_condition(relation: QRelationalEnum, answers: dict) -> dict:
    return {"question_index": 0, "relation": relation.value, "answers": answers}


@pytest.mark.parametrize(
    "parent_type, conditions, parent_answer, expected",
    [
        pytest.param(
            QuestionTypeEnum.INTEGER,
            [make_condition(QRelationalEnum.LARGER_THAN, {"number": 10})],
            NumberAnswer(number=20),
            True,
            id="integer-larger-than",
        ),
        pytest.param(
            QuestionTypeEnum.INTEGER,
            [make_condition(QRelationalEnum.CONTAINS, {"number": 5})],
            NumberAnswer(number=51),
            True,
            id="integer-contains",
        ),
        pytest.param(
            QuestionTypeEnum.STRING,
            [make_condition(QRelationalEnum.CONTAINS, {"text": "fever"})],
            TextAnswer(text="high fever"),
            True,
            id="text-contains",
        ),
        pytest.param(
            QuestionTypeEnum.DATE,
            [make_condition(QRelationalEnum.EQUAL_TO, {"number": 1_700_000_000})],
            DateAnswer(date="1700000000"),
            True,
            id="date-equals-number",
        ),
        pytest.param(
            QuestionTypeEnum.INTEGER,
            [
                make_condition(QRelationalEnum.LARGER_THAN, {"number": 10}),
                make_condition(QRelationalEnum.SMALLER_THAN, {"number": 15}),
            ],
            NumberAnswer(number=20),
            False,
            id="one-of-two-conditions-met",
        ),
        pytest.param(
            QuestionTypeEnum.MULTIPLE_CHOICE,
            [make_condition(QRelationalEnum.EQUAL_TO, {"mc_id_array": [0]})],
            TextAnswer(text="Yes"),
            False,
            id="wrong-answer-type",
        ),
    ],
)
def test_is_question_visible(parent_type, conditions, parent_answer, expected):
    parent = make_question(PARENT_ID, parent_type, order=0)
    child = make_question(
        CHILD_ID, QuestionTypeEnum.STRING, order=1, visible_condition=conditions
    )
    answers = [FormAnswerBase(question_id=PARENT_ID, answer=parent_answer)]

    assert is_question_visible(child, [parent, child], answers) is expected
