from typing import Optional, Union

from pydantic import Field, RootModel, model_validator
from typing_extensions import Self

from common.commonUtil import get_current_time
from enums import QRelationalEnum, QuestionTypeEnum, ValidationRuleTypeEnum
from validation import CradleBaseModel
from validation.shared_models import LangVersion, MultiLangText  # noqa: F401


class FormTemplateIdPath(CradleBaseModel):
    form_template_id: str


class FormTemplateV2Response(CradleBaseModel):
    """Response model for a single shallow form template V2, without any questions"""

    id: str
    form_classification_id: str
    version: int
    archived: bool
    name: str
    date_created: int = Field(default_factory=get_current_time)

    model_config = dict(
        openapi_extra={
            "description": "Form Template object",
        }
    )


class FormTemplateListV2Response(CradleBaseModel):
    """Response model for list of form templates V2"""

    templates: list[FormTemplateV2Response]


class FormTemplateLangList(CradleBaseModel):
    """Response model for list of available form templates languages"""

    langVersions: list[str]


class GetAllFormTemplatesV2Query(CradleBaseModel):
    include_archived: bool = Field(
        False, description="If true, archived Form Templates will be included."
    )
    lang: str = Field("English", description="Language code for template names.")


class GetFormTemplateV2Query(CradleBaseModel):
    lang: Optional[str] = Field(
        None,
        description="Language code for translations. If not provided, returns string_ids.",
    )


class AnswerTypeNumber(CradleBaseModel):
    number: float


class AnswerTypeText(CradleBaseModel):
    text: str


class AnswerTypeMCId(CradleBaseModel):
    mc_id_array: list[int]


class AnswerTypeDate(CradleBaseModel):
    date: str


class AnswerTypeTime(CradleBaseModel):
    time: str
    offset: int = Field(
        strict=True  # Inputted answer MUST be int
    )


AnswerType = Union[
    AnswerTypeNumber,
    AnswerTypeText,
    AnswerTypeMCId,
    AnswerTypeDate,
    AnswerTypeTime,
]


class VisibleCondition(CradleBaseModel, use_enum_values=True):
    """
    Valid example:
        {
            "question_index": 1,
            "relation": "EQUAL_TO",
            "answers": {
                "number": 5
            }
        }
    """

    question_index: int
    answers: AnswerType
    relation: QRelationalEnum


class ValidationRule(CradleBaseModel, use_enum_values=True):
    """
    A constraint to check the validity between two questions' answers.

    Valid example (age and DoB):
        {
            "type": "AGE_MATCHES_DATE",
            "other_user_question_id": "patient_dob",
            "tolerance": 0,
            "message": "Age does not match date of birth"
        }
    """

    type: ValidationRuleTypeEnum
    other_user_question_id: str
    tolerance: int = Field(default=0, ge=0)
    message: Optional[str] = None


class MCOption(CradleBaseModel):
    string_id: Optional[str] = None
    translations: MultiLangText

    class Config:
        extra = "forbid"


class FormTemplateQuestion(CradleBaseModel):
    id: str
    form_template_id: str
    question_type: QuestionTypeEnum
    order: int

    question_text: MultiLangText
    question_string_id: Optional[str] = None

    category_index: Optional[int] = None
    required: bool
    has_comment_attached: Optional[bool] = False
    allow_future_dates: Optional[bool] = None
    allow_past_dates: Optional[bool] = None

    visible_condition: Optional[list[VisibleCondition]] = []
    validation_rules: Optional[list[ValidationRule]] = []

    string_max_length: Optional[int] = None
    string_max_lines: Optional[int] = None

    num_min: Optional[float] = None
    num_max: Optional[float] = None
    units: Optional[str] = None

    user_question_id: Optional[str] = None

    mc_options: Optional[list[MCOption]] = None


class FormClassificationBase(CradleBaseModel):
    name: MultiLangText


class FormClassification(FormClassificationBase):
    id: Optional[str] = None
    name_string_id: Optional[str] = None


class UpdateFormClassificationRequest(FormClassificationBase):
    pass


class FormClassificationList(CradleBaseModel):
    classifications: list[FormClassification]


class FormTemplate(CradleBaseModel):
    id: str
    version: int
    archived: Optional[bool] = False
    classification: FormClassification
    date_created: int = Field(default_factory=get_current_time)
    questions: Optional[list[FormTemplateQuestion]] = []


class FormTemplateList(RootModel[list[FormTemplate]]):
    """
    List response for getting all form templates under a form classification
    """


class FormTemplateVersionPath(CradleBaseModel):
    form_template_id: str
    version: str = Field(..., description="Form Template version.")


class ArchiveFormTemplateQuery(CradleBaseModel):
    archived: bool = Field(
        True,
        description="If true, the Form Template will be archived. If false, the Form Template will be unarchived.",
    )


class FormTemplateUploadQuestion(FormTemplateQuestion):
    id: Optional[str] = None
    form_template_id: Optional[str] = None


class FormTemplateUploadRequest(FormTemplate):
    id: Optional[str] = None
    version: Optional[int] = 1
    questions: list[FormTemplateUploadQuestion]

    @model_validator(mode="after")
    def validate_question_rules(self) -> Self:
        by_user_id = {
            q.user_question_id: q for q in self.questions if q.user_question_id
        }
        for q in self.questions:
            for rule in q.validation_rules or []:
                other = by_user_id.get(rule.other_user_question_id)
                if other is None:
                    raise ValueError(
                        f"Validation rule references unknown question "
                        f"'{rule.other_user_question_id}'."
                    )
                if other is q:
                    raise ValueError(
                        "A validation rule cannot reference its own question."
                    )

                if rule.type == ValidationRuleTypeEnum.AGE_MATCHES_DATE:
                    if q.question_type not in (
                        QuestionTypeEnum.INTEGER.value,
                        QuestionTypeEnum.DECIMAL.value,
                    ) or other.question_type not in (
                        QuestionTypeEnum.DATE.value,
                        QuestionTypeEnum.DATETIME.value,
                    ):
                        raise ValueError(
                            "AGE_MATCHES_DATE must be on a number question and "
                            "reference a date question."
                        )
        return self

    @model_validator(mode="after")
    def validate_category_indices(self) -> Self:
        by_order = {q.order: q for q in self.questions}

        for q in self.questions:
            if q.category_index is None:
                continue
            parent = by_order.get(q.category_index)
            if parent is None:
                raise ValueError(
                    f"Question {q.order} has category_index {q.category_index}, "
                    "which does not match any question."
                )
            if parent.question_type != QuestionTypeEnum.CATEGORY.value:
                raise ValueError(
                    f"Question {q.order} has category_index {q.category_index}, "
                    "which is not a category."
                )

        for q in self.questions:
            seen = {q.order}
            current = q.category_index
            while current is not None:
                if current in seen:
                    raise ValueError(
                        f"The category chain for question {q.order} loops back "
                        "on itself."
                    )
                seen.add(current)
                current = by_order[current].category_index
        return self


class NumberAnswer(AnswerTypeNumber):
    comment: Optional[str] = None


class TextAnswer(AnswerTypeText):
    comment: Optional[str] = None


class MCAnswer(AnswerTypeMCId):
    comment: Optional[str] = None


class DateAnswer(AnswerTypeDate):
    comment: Optional[str] = None


class TimeAnswer(AnswerTypeTime):
    comment: Optional[str] = None


AnswerValue = Union[
    NumberAnswer,
    TextAnswer,
    MCAnswer,
    DateAnswer,
    TimeAnswer,
]


class FormAnswerBase(CradleBaseModel):
    question_id: str
    answer: AnswerValue


class CreateFormAnswerRequest(FormAnswerBase):
    """Answer in a request to create a form submission"""


class UpdateFormAnswerRequest(CradleBaseModel):
    """Answer in a request to update a form submission"""

    id: str
    answer: AnswerValue


class FormAnswer(FormAnswerBase, extra="forbid"):
    """Model representing a submitted answer in a FormSubmission"""

    id: Optional[str] = None
    form_submission_id: Optional[str] = None


class FormSubmission(CradleBaseModel, extra="forbid"):
    """Model representing a submitted Form"""

    id: str
    form_template_id: str
    patient_id: str
    user_id: int
    date_submitted: int
    last_edited: int
    lang: str
    archived: bool
    revision: int = Field(default=1, ge=1)

    @model_validator(mode="after")
    def validate_date_sequence(self) -> Self:
        """Raise if last_edited is before date_submitted."""
        if self.last_edited is not None and self.last_edited < self.date_submitted:
            raise ValueError(
                "last_edited cannot be before date_submitted.",
            )
        return self


class AnswerWithQuestion(FormAnswer):
    question_type: QuestionTypeEnum
    question_text: str
    mc_options: list[str]
    order: int


class CreateFormSubmissionRequest(CradleBaseModel):
    """Request body for creating a new form submission"""

    id: Optional[str] = None
    form_template_id: str
    patient_id: str
    lang: str = "English"
    answers: list[CreateFormAnswerRequest]


class FormSubmissionWithAnswers(FormSubmission):
    id: Optional[str] = None
    date_submitted: Optional[int] = Field(default_factory=get_current_time)
    last_edited: Optional[int] = Field(default_factory=get_current_time)
    answers: Optional[list[AnswerWithQuestion]]


class FormIdPath(CradleBaseModel):
    form_submission_id: str


class UpdateFormRequestBody(CradleBaseModel):
    """
    Request body for updating a submitted Form
    """

    answers: list[UpdateFormAnswerRequest]


class ReplacementFormAnswer(FormAnswerBase, extra="forbid"):
    """Question and value only; answer IDs remain server-owned."""


class ReplaceFormRequestBody(CradleBaseModel, extra="forbid"):
    """Complete answer set; omitted optional questions become unanswered."""

    expected_revision: int = Field(ge=1, strict=True)
    answers: list[ReplacementFormAnswer]

    @model_validator(mode="after")
    def validate_unique_questions(self) -> Self:
        question_ids = [answer.question_id for answer in self.answers]
        if len(question_ids) != len(set(question_ids)):
            raise ValueError("Each question may have only one answer.")
        return self
