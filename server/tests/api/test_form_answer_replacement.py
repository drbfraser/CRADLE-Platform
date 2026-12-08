import json
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from pydantic import ValidationError
from werkzeug.exceptions import Forbidden, HTTPException

from api.resources import forms_v2
from common import form_utils
from enums import QuestionTypeEnum
from models import FormAnswerOrmV2, FormSubmissionOrmV2
from tests.common.form_utils.helpers import make_question
from validation.formsV2_models import (
    CreateFormSubmissionRequest,
    FormIdPath,
    ReplaceFormRequestBody,
    UpdateFormRequestBody,
)


@pytest.fixture
def form_context(monkeypatch):
    questions = [
        SimpleNamespace(
            id=question_id,
            required=question_id == "required",
            question_type=QuestionTypeEnum.STRING,
            string_max_length=100,
            visible_condition="[]",
            user_question_id=None,
            validation_rules="[]",
        )
        for question_id in ("required", "optional", "new")
    ]
    template = SimpleNamespace(questions=questions)
    form = FormSubmissionOrmV2(
        id="submission",
        form_template_id="template",
        patient_id="patient",
        user_id=1,
        date_submitted=100,
        last_edited=100,
        lang="English",
        archived=False,
        revision=1,
        answers=[
            FormAnswerOrmV2(
                id=question_id + "-answer",
                question_id=question_id,
                answer=json.dumps({"text": "Original", "comment": None}),
            )
            for question_id in ("required", "optional")
        ],
    )
    session = Mock()
    monkeypatch.setattr(
        forms_v2, "load_authorized_patient_resource", Mock(return_value=form)
    )
    query = session.query.return_value.filter_by.return_value
    query.populate_existing.return_value.with_for_update.return_value.one_or_none.return_value = form
    query.populate_existing.return_value.with_for_update.return_value.all.return_value = list(
        form.answers
    )
    monkeypatch.setattr(forms_v2.crud, "db_session", session)
    monkeypatch.setattr(forms_v2.crud, "read", Mock(return_value=template))
    monkeypatch.setattr(
        forms_v2.user_utils, "get_current_user_from_jwt", lambda: {"id": 7}
    )
    monkeypatch.setattr(forms_v2, "get_current_time", lambda: 100)
    return form, template, session


def replacement(answers=None, revision=1):
    if answers is None:
        answers = [{"question_id": "required", "answer": {"text": "Updated"}}]
    return ReplaceFormRequestBody(
        expected_revision=revision,
        answers=answers,
    )


def test_replacement_checks_patient_access_before_locking(form_context, monkeypatch):
    form, _, session = form_context
    monkeypatch.setattr(
        forms_v2, "load_authorized_patient_resource", Mock(side_effect=Forbidden())
    )
    with pytest.raises(Forbidden):
        forms_v2.replace_form_answers(
            FormIdPath(form_submission_id=form.id), replacement()
        )
    session.query.assert_not_called()
    session.commit.assert_not_called()


def test_replace_updates_adds_and_omits_optional_answers(form_context):
    form, _, session = form_context
    body = replacement(
        [
            {"question_id": "required", "answer": {"text": "Updated"}},
            {"question_id": "new", "answer": {"text": "Added"}},
        ]
    )
    result, status = forms_v2.replace_form_answers(
        FormIdPath(form_submission_id=form.id), body
    )
    assert status == 200
    assert result["revision"] == 2
    assert form.user_id == 7
    assert form.date_submitted == 100
    assert form.patient_id == "patient"
    assert form.form_template_id == "template"
    assert [answer.question_id for answer in form.answers] == ["required", "new"]
    assert form.answers[0].id == "required-answer"
    assert json.loads(form.answers[1].answer)["text"] == "Added"
    session.commit.assert_called_once()


def test_clearing_all_optional_answers_can_be_read_back(form_context):
    form, template, session = form_context
    for question in template.questions:
        question.required = False
    path = FormIdPath(form_submission_id=form.id)

    _, status = forms_v2.replace_form_answers(path, replacement(answers=[]))
    assert status == 200
    result = forms_v2.get_form(path)

    assert result["answers"] == []
    assert result["revision"] == 2
    assert result["id"] == form.id
    session.commit.assert_called_once()


@pytest.mark.parametrize("revision, archived", [(2, False), (1, True)])
def test_stale_or_archived_form_is_not_changed(form_context, revision, archived):
    form, _, session = form_context
    form.revision = revision
    form.archived = archived
    with pytest.raises(HTTPException) as error:
        forms_v2.replace_form_answers(
            FormIdPath(form_submission_id=form.id), replacement()
        )
    assert error.value.code == 409
    assert json.loads(form.answers[0].answer)["text"] == "Original"
    session.commit.assert_not_called()


@pytest.mark.parametrize(
    "answers",
    [
        [],
        [{"question_id": "required", "answer": {"text": ""}}],
        [{"question_id": "required", "answer": {"number": 1}}],
        [{"question_id": "required", "answer": {"text": "x" * 101}}],
        [
            {"question_id": "required", "answer": {"text": "Updated"}},
            {"question_id": "foreign", "answer": {"text": "Wrong template"}},
        ],
    ],
)
def test_invalid_replacement_keeps_all_original_answers(form_context, answers):
    form, _, session = form_context
    original = list(form.answers)
    with pytest.raises(HTTPException) as error:
        forms_v2.replace_form_answers(
            FormIdPath(form_submission_id=form.id), replacement(answers)
        )
    assert error.value.code == 422
    assert form.answers == original
    assert json.loads(form.answers[0].answer)["text"] == "Original"
    assert form.revision == 1
    session.commit.assert_not_called()


def test_patch_invalidates_an_earlier_revision_even_in_the_same_second(form_context):
    form, _, session = form_context
    path = FormIdPath(form_submission_id=form.id)
    forms_v2.update_form(
        path,
        UpdateFormRequestBody(
            answers=[
                {
                    "id": "required-answer",
                    "answer": {"text": "Web edit"},
                }
            ]
        ),
    )
    assert form.last_edited == 100
    assert form.revision == 2
    with pytest.raises(HTTPException) as error:
        forms_v2.replace_form_answers(path, replacement())
    assert error.value.code == 409
    assert json.loads(form.answers[0].answer)["text"] == "Web edit"
    session.commit.assert_called_once()


@pytest.mark.parametrize("date", ["1", "legacy-date"])
@pytest.mark.parametrize(
    "question_type", [QuestionTypeEnum.DATE, QuestionTypeEnum.DATETIME]
)
def test_unchanged_historical_date_does_not_block_other_edits(
    form_context, date, question_type
):
    form, template, _ = form_context
    template.questions[1] = SimpleNamespace(
        id="optional",
        required=False,
        question_type=question_type,
        allow_past_dates=False,
        allow_future_dates=None,
        user_question_id=None,
        validation_rules="[]",
    )
    form.answers[1].answer = json.dumps({"date": date})
    body = replacement(
        [
            {"question_id": "required", "answer": {"text": "Updated"}},
            {"question_id": "optional", "answer": {"date": date}},
        ]
    )
    assert form_utils.validate_replacement_answers(form, body.answers).ok
    body.answers[1].answer.date = "2"
    assert not form_utils.validate_replacement_answers(form, body.answers).ok
    body.answers[1].answer.date = "new-invalid-date"
    result = form_utils.validate_replacement_answers(form, body.answers)
    assert not result.ok
    assert result.msg == "Date must be Unix seconds."


@pytest.mark.parametrize("method", ["POST", "PATCH"])
def test_create_and_patch_reject_wrong_answer_type(form_context, monkeypatch, method):
    form, _, session = form_context
    create = Mock()
    monkeypatch.setattr(forms_v2.crud, "create", create)
    monkeypatch.setattr(forms_v2, "require_patient_access", Mock())
    with pytest.raises(HTTPException) as error:
        if method == "POST":
            forms_v2.submit_form(
                CreateFormSubmissionRequest(
                    patient_id="patient",
                    form_template_id="template",
                    lang="English",
                    answers=[{"question_id": "required", "answer": {"number": 1}}],
                )
            )
        else:
            forms_v2.update_form(
                FormIdPath(form_submission_id=form.id),
                UpdateFormRequestBody(
                    answers=[{"id": "required-answer", "answer": {"number": 1}}]
                ),
            )
    assert error.value.code == 422
    assert json.loads(form.answers[0].answer)["text"] == "Original"
    assert form.revision == 1
    create.assert_not_called()
    session.commit.assert_not_called()


@pytest.mark.parametrize("method", ["POST", "PUT"])
@pytest.mark.parametrize(
    "parent_choice, accepted",
    [
        pytest.param(1, True, id="hidden-child"),
        pytest.param(0, False, id="visible-child"),
    ],
)
def test_required_answer_can_be_omitted_only_when_hidden(
    form_context, monkeypatch, method, parent_choice, accepted
):
    form, template, session = form_context
    original = list(form.answers)
    template.questions = [
        make_question(
            "parent",
            QuestionTypeEnum.MULTIPLE_CHOICE,
            required=True,
            mc_options=["yes", "no"],
            order=0,
        ),
        make_question(
            "child",
            QuestionTypeEnum.STRING,
            required=True,
            order=1,
            visible_condition=[
                {
                    "question_index": 0,
                    "relation": "EQUAL_TO",
                    "answers": {"mc_id_array": [0]},
                }
            ],
        ),
    ]
    answers = [{"question_id": "parent", "answer": {"mc_id_array": [parent_choice]}}]
    create = Mock()
    monkeypatch.setattr(forms_v2.crud, "create", create)
    monkeypatch.setattr(forms_v2, "require_patient_access", Mock())
    monkeypatch.setattr(forms_v2.orm_serializer, "unmarshal", Mock(return_value=form))

    def send():
        if method == "POST":
            return forms_v2.submit_form(
                CreateFormSubmissionRequest(
                    patient_id="patient",
                    form_template_id="template",
                    answers=answers,
                )
            )
        return forms_v2.replace_form_answers(
            FormIdPath(form_submission_id=form.id), replacement(answers)
        )

    if accepted:
        _, status = send()
        if method == "POST":
            assert status == 201
            create.assert_called_once()
        else:
            assert status == 200
            session.commit.assert_called_once()
    else:
        with pytest.raises(HTTPException) as error:
            send()
        assert error.value.code == 422
        assert form.answers == original
        create.assert_not_called()
        session.commit.assert_not_called()


@pytest.mark.parametrize(
    "body",
    [
        {"answers": []},
        {"expectedRevision": 0, "answers": []},
        {"expectedRevision": True, "answers": []},
        {
            "expectedRevision": 1,
            "answers": [
                {"questionId": "q", "answer": {"text": "one"}},
                {"questionId": "q", "answer": {"text": "two"}},
            ],
        },
        {"expectedRevision": 1, "answers": [{"questionId": "q", "answer": None}]},
    ],
)
def test_replacement_requires_revision_and_unique_non_null_answers(body):
    with pytest.raises(ValidationError):
        ReplaceFormRequestBody(**body)


def test_replacement_accepts_camel_case_contract():
    body = ReplaceFormRequestBody(
        expectedRevision=1,
        answers=[
            {
                "questionId": "q",
                "answer": {"text": "Answer"},
            }
        ],
    )
    assert body.expected_revision == 1
    assert body.answers[0].question_id == "q"


def test_patch_checks_age_against_stored_date_of_birth(form_context):
    form, template, session = form_context
    utc = timezone.utc
    form.date_submitted = int(datetime(2026, 6, 15, tzinfo=utc).timestamp())
    dob = int(datetime(2000, 1, 1, tzinfo=utc).timestamp())
    template.questions = [
        make_question(
            "age",
            QuestionTypeEnum.INTEGER,
            user_question_id="patient_age",
            validation_rules=[
                {
                    "type": "AGE_MATCHES_DATE",
                    "other_user_question_id": "patient_dob",
                    "tolerance": 0,
                }
            ],
        ),
        make_question("dob", QuestionTypeEnum.DATE, user_question_id="patient_dob"),
    ]
    form.answers = [
        FormAnswerOrmV2(
            id="age-answer",
            question_id="age",
            answer=json.dumps({"number": 26, "comment": None}),
        ),
        FormAnswerOrmV2(
            id="dob-answer",
            question_id="dob",
            answer=json.dumps({"date": str(dob), "comment": None}),
        ),
    ]
    locked_query = session.query.return_value.filter_by.return_value
    locked_query.populate_existing.return_value.with_for_update.return_value.all.return_value = list(
        form.answers
    )

    with pytest.raises(HTTPException) as error:
        forms_v2.update_form(
            FormIdPath(form_submission_id=form.id),
            UpdateFormRequestBody(
                answers=[{"id": "age-answer", "answer": {"number": 20}}]
            ),
        )

    assert error.value.code == 422
    session.commit.assert_not_called()
