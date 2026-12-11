from __future__ import annotations

import json
import math
import re
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Literal, NamedTuple, Optional

import data.db_operations as crud
from common import commonUtil
from common.form_visibility import is_question_visible
from enums import QuestionTypeEnum
from models import (
    FormClassificationOrm,
    FormClassificationOrmV2,
    FormOrm,
    FormQuestionTemplateOrmV2,
    FormSubmissionOrmV2,
    FormTemplateOrm,
    FormTemplateOrmV2,
    LangVersionOrmV2,
    QuestionOrm,
)
from validation.formsV2_models import (
    AnswerWithQuestion,
    DateAnswer,
    FormAnswer,
    FormAnswerBase,
    FormClassification,
    FormTemplateUploadQuestion,
    FormTemplateUploadRequest,
    MCAnswer,
    NumberAnswer,
    ReplacementFormAnswer,
    TextAnswer,
    TimeAnswer,
)

if TYPE_CHECKING:
    from validation.shared_models import MultiLangText

FORM_NOT_FOUND_MSG = "Form with ID: ({}) not found."


def filter_template_questions_dict(form_template: dict):
    """Filter a form template dict to only include blank (non-submitted) questions."""
    form_template["questions"] = [
        question
        for question in form_template["questions"]
        if question.get("form_id") is None
    ]
    return form_template


def filter_template_questions_orm(form_template_orm: FormTemplateOrm):
    """Filters a FormTemplateOrm object to only include blank questions."""
    form_template_orm.questions = [
        question for question in form_template_orm.questions if question.form_id is None
    ]
    return form_template_orm


def assign_form_or_template_ids(model, req: dict) -> None:
    """
    Assign form id if not provided.
    Assign question id and form_id or form_template_id.
    Assign lang version question_id.
    Therefore, we can create the form or template one time.
    """
    if req.get("classification") is not None:
        if req["classification"].get("id") is None:
            req["classification"]["id"] = commonUtil.get_uuid()
        if req.get("form_classification_id") is None:
            req["form_classification_id"] = req["classification"].get("id")

    # assign form id if not provided.
    if req.get("id") is None:
        req["id"] = commonUtil.get_uuid()

    id = req["id"]

    if model is FormClassificationOrm:
        return

    # assign question id and form_id or form_template_id.
    # assign lang version question_id.
    for question in req["questions"]:
        if question.get("id") is None:
            question["id"] = commonUtil.get_uuid()

        if model is FormOrm:
            question["form_id"] = id
            question["form_template_id"] = None

        elif model is FormTemplateOrm:
            question["form_template_id"] = id

        if question.get("lang_versions") is not None:
            for version in question.get("lang_versions"):
                version["question_id"] = question["id"]


def _assign_id(obj, field: str):
    """Assign a new UUID to obj.field if it is not already set."""
    if getattr(obj, field, None) is None:
        setattr(obj, field, commonUtil.get_uuid())


def assign_form_template_ids_v2(req: FormTemplateUploadRequest) -> None:
    """
    Mutates the request dict to assign ALL required UUIDs:
    - template.id
    - classification.id + name_string_id
    - question.id + question_string_id
    - mc option string_ids
    """
    classification = req.classification
    if not classification:
        raise ValueError("Classification is required for form template upload")

    # Classification core IDs
    _assign_id(classification, "id")
    _assign_id(classification, "name_string_id")

    # Template ID
    req.id = commonUtil.get_uuid()
    template_id = req.id

    # Questions
    for question in req.questions:
        question.id = commonUtil.get_uuid()
        question.form_template_id = template_id

        # Question text (string_id)
        if question.question_text:
            _assign_id(question, "question_string_id")

        # MC option string_ids
        mc_opts = question.mc_options
        if mc_opts:
            for opt in mc_opts:
                _assign_id(opt, "string_id")


def assign_form_ids_v2(req: dict) -> None:
    """
    Mutates the request dict to assign ALL required UUIDs:
    - submission.id
    - answer.id
    """
    if req.get("id") is None:
        req["id"] = commonUtil.get_uuid()
    submission_id = req["id"]

    # Answers
    for answer in req["answers"]:
        answer["id"] = commonUtil.get_uuid()
        answer["form_submission_id"] = submission_id


def getCsvFromFormTemplate(form_template: FormTemplateOrm):
    """
    Returns a CSV string from a FormTemplate object.
    """

    def get_question_lang_list(question: QuestionOrm):
        """Return a list of language codes for all lang versions of a question."""
        lang_list = []
        for lang in question.lang_versions:
            lang_list.append(lang.lang)
        return lang_list

    def list_to_csv(rows: list):
        """Convert a list of rows to a CSV-formatted string with quoted cells."""
        csv_str = ""

        def format_cell(cell: str):
            """Wrap a cell value in double quotes, substituting empty string for None."""
            return '"{}"'.format(cell if cell is not None else "")

        for row in rows:
            row = [format_cell(cell) for cell in row]

            csv_str += ",".join(row)
            csv_str += "\n"

        return csv_str

    def mcoptions_to_str(mcoptions: str):
        """Parse a JSON MC options string and return the option texts as a comma-separated string."""
        mcoptions = json.loads(mcoptions)
        options = [option["opt"] for option in mcoptions]

        return ",".join(options) if mcoptions is not None else ""

    def get_visible_condition_options(
        visible_condition: str,
        questions: list[QuestionOrm],
    ):
        """Return a string describing the visible condition options for the first condition."""
        visible_conditions = json.loads(visible_condition)

        if visible_conditions is None or len(visible_conditions) == 0:
            return ""

        visible_condition = visible_conditions[0]
        parent_question_id = visible_condition["question_index"]
        parent_question = questions[parent_question_id]

        if parent_question is None:
            return ""

        mc_options = json.loads(parent_question.lang_versions[0].mc_options)

        optionIndices = visible_condition["answers"]["mc_id_array"]

        options = [mc_options[i]["opt"] for i in optionIndices]

        return ",".join(options) if visible_condition is not None else ""

    questions: list[QuestionOrm] = form_template.questions

    questions = sorted(questions, key=lambda q: q.question_index)

    rows = [
        [
            "Name",
            form_template.classification.name,
            "Languages",
            ",".join(get_question_lang_list(questions[0])),
            "",
            "",
            "",
            "",
            "",
            "",
            "",
        ],
        [
            "Version",
            form_template.version,
            "",
            "",
            "",
            "",
            "",
            "",
            "",
            "",
            "",
        ],
        [
            "",
            "",
            "",
            "",
            "",
            "",
            "",
            "Integer/Decimal only",
            "",
            "String Only",
            "MC Only",
        ],
        [
            "Question ID",
            "Question Text",
            "Type",
            "Language",
            "Required",
            "Units",
            "Visible If",
            "Min",
            "Max",
            "# Lines",
            "Options",
        ],
        [
            "",
            "",
            "",
            "",
            "",
            "",
            "",
            "",
            "",
            "",
            "",
        ],
    ]

    for question in questions:
        row = [
            question.form_template_id,
            question.lang_versions[0].question_text,
            question.question_type.value,
            question.lang_versions[0].lang,
            "Y" if question.required else "N",
            question.units,
            get_visible_condition_options(
                question.visible_condition,
                questions=questions,
            ),
            question.num_min,
            question.num_max,
            question.string_max_length,
            mcoptions_to_str(question.lang_versions[0].mc_options),
        ]
        rows.append(row)

        for lang in question.lang_versions[1:]:
            row = [
                "",
                lang.question_text,
                "",
                lang.lang,
                "",
                "",
                "",
                "",
                "",
                "",
                mcoptions_to_str(lang.mc_options),
            ]
            rows.append(row)

    return list_to_csv(rows)


def read_all_translations(string_id: str) -> list[LangVersionOrmV2]:
    """Return all LangVersionOrmV2 entries for a given string_id as a list."""
    return crud.read_all(LangVersionOrmV2, string_id=string_id) or []


def getCsvFromFormTemplateV2(form_template: FormTemplateOrmV2) -> str:
    """
    Returns a CSV string for a FormTemplateOrmV2, including all language versions,
    multiple-choice options, and visible-if conditions.
    """

    def fmt(cell):
        """Wrap a cell value in double quotes, substituting empty string for None."""
        return f'"{cell if cell is not None else ""}"'

    def list_to_csv(rows: list[list[str]]):
        """Convert a list of rows to a CSV-formatted string."""
        return "\n".join([",".join(map(fmt, row)) for row in rows]) + "\n"

    def get_mc_options_text(mc_options_json: str):
        """Return mapping of {lang: 'option1, option2, ...'} for all option translations."""
        if not mc_options_json:
            return {}

        try:
            option_ids = json.loads(mc_options_json)
        except Exception:
            return {}

        lang_map = {}
        for opt_id in option_ids:
            versions = read_all_translations(opt_id)
            for v in versions:
                lang_map.setdefault(v.lang, []).append(v.text)

        return {lang: ", ".join(texts) for lang, texts in lang_map.items()}

    def get_visible_if_text(visible_condition_json: str):
        """Return visible-if info, fallback to raw JSON."""
        try:
            conditions = json.loads(visible_condition_json)
            if not conditions:
                return ""
            return json.dumps(conditions, ensure_ascii=False)
        except Exception:
            return visible_condition_json or ""

    def get_all_languages():
        """Aggregate all languages across all questions."""
        langs = set()
        for q in form_template.questions:
            for lv in read_all_translations(q.question_string_id):
                langs.add(lv.lang)
        return sorted(langs)

    # Build CSV
    questions = sorted(form_template.questions, key=lambda q: q.order)
    classification_translations = read_all_translations(
        form_template.classification.name_string_id
    )
    all_langs = get_all_languages()

    rows = [
        [
            "Form Name",
            classification_translations[0].text
            if classification_translations
            else form_template.classification.name_string_id,
            "Languages",
            ",".join(all_langs),
        ],
        ["Version", str(form_template.version)],
        [],
        [
            "Question ID",
            "Question Text",
            "Type",
            "Language",
            "Required",
            "Units",
            "Visible If",
            "Min",
            "Max",
            "# Lines",
            "Choices",
            "User Question ID",
            "Order",
            "Category Index",
        ],
    ]

    for q in questions:
        question_langs = read_all_translations(q.question_string_id)
        choices_by_lang = get_mc_options_text(q.mc_options)
        visible_if_text = get_visible_if_text(q.visible_condition)

        # First row: main question (with metadata)
        for i, q_lang in enumerate(question_langs):
            rows.append(
                [
                    q.id if i == 0 else "",
                    q_lang.text,
                    q.question_type.value if i == 0 else "",
                    q_lang.lang,
                    "Y" if (i == 0 and q.required) else "",
                    q.units if i == 0 else "",
                    visible_if_text if i == 0 else "",
                    q.num_min if i == 0 else "",
                    q.num_max if i == 0 else "",
                    q.string_max_lines if i == 0 else "",
                    choices_by_lang.get(q_lang.lang, ""),
                    q.user_question_id if i == 0 else "",
                    q.order if i == 0 else "",
                    q.category_index if i == 0 else "",
                ]
            )

        # If a question has no translation at all
        if not question_langs:
            rows.append(
                [
                    q.id,
                    f"[{q.question_string_id}]",
                    q.question_type.value,
                    "",
                    "Y" if q.required else "",
                    q.units or "",
                    visible_if_text,
                    q.num_min or "",
                    q.num_max or "",
                    q.string_max_lines or "",
                    "",
                    q.user_question_id,
                    q.order,
                    q.category_index or "",
                ]
            )

    return list_to_csv(rows)


def resolve_string_text(string_id: str, lang: str = "English") -> str | None:
    """
    Resolve the string name by looking up the the string_id and lang.

    :param string_id: String id to look up the text
    :param lang: Language for translation
    :return: Translated name or None if not found
    """
    translation = crud.read(LangVersionOrmV2, string_id=string_id, lang=lang)

    return translation.text if translation else None


def _get_mc_list(q: dict) -> list[str]:
    """Get the multiple-choice options list (if present)."""
    if "mc_options" in q:
        return q["mc_options"]
    return []


def format_template(template: dict, available_langs: list[str]) -> dict:
    """
    Format a marshalled template into a multi-language version.
    Every string field becomes a dict of {lang: text}.
    """
    if not template:
        return {}

    questions = template.get("questions", [])
    formatted = template.copy()

    # resolve different classification language versions
    classification = formatted.get("classification")
    if classification and classification.get("name_string_id"):
        sid = classification["name_string_id"]
        classification["name"] = {
            lang: resolve_string_text(sid, lang) for lang in available_langs
        }

    # remove unneeded FK
    formatted.pop("form_classification_id", None)

    # resolve different question language versions
    new_questions = []
    for q in questions:
        q = q.copy()

        # question text
        sid = q.get("question_string_id", None)
        if sid:
            q["question_text"] = {
                lang: resolve_string_text(sid, lang) for lang in available_langs
            }

        # MC options
        if q["question_type"] in (
            QuestionTypeEnum.MULTIPLE_CHOICE.value,
            QuestionTypeEnum.MULTIPLE_SELECT.value,
        ):
            mc_list = _get_mc_list(q)
            q["mc_options"] = [
                {
                    "string_id": opt,
                    "translations": {
                        lang: resolve_string_text(opt, lang) for lang in available_langs
                    },
                }
                for opt in mc_list
            ]

        new_questions.append(q)

    formatted["questions"] = new_questions
    return formatted


def lang_version_exists(string_id: str, lang: str):
    """Return True if a LangVersionOrmV2 entry exists for the given string_id and language."""
    return crud.read(LangVersionOrmV2, string_id=string_id, lang=lang) is not None


error_codes = Optional[Literal[422, 404]]


class ValidationResult(NamedTuple):
    ok: bool
    msg: str
    code: error_codes


def validate_answer_type(question, answer) -> ValidationResult:
    """Check the answer shape before accessing question-specific values."""
    expected_types = {
        QuestionTypeEnum.INTEGER: NumberAnswer,
        QuestionTypeEnum.DECIMAL: NumberAnswer,
        QuestionTypeEnum.STRING: TextAnswer,
        QuestionTypeEnum.MULTIPLE_CHOICE: MCAnswer,
        QuestionTypeEnum.MULTIPLE_SELECT: MCAnswer,
        QuestionTypeEnum.DATE: DateAnswer,
        QuestionTypeEnum.DATETIME: DateAnswer,
        QuestionTypeEnum.TIME: TimeAnswer,
    }
    expected_type = expected_types.get(question.question_type)
    if expected_type is None:
        return ValidationResult(
            False, f"Question type '{question.question_type}' not supported", code=422
        )
    if not isinstance(answer, expected_type):
        if question.question_type == QuestionTypeEnum.TIME:
            return ValidationResult(
                False, "TIME questions require a TIME answer", code=422
            )
        return ValidationResult(False, "Answer type does not match question.", code=422)
    if isinstance(answer, NumberAnswer):
        if not math.isfinite(answer.number) or (
            question.question_type == QuestionTypeEnum.INTEGER
            and not answer.number.is_integer()
        ):
            return ValidationResult(False, "Invalid numeric answer.", code=422)
    if isinstance(answer, TextAnswer) and not answer.text.strip():
        return ValidationResult(False, "Omit unanswered optional questions.", code=422)
    if isinstance(answer, MCAnswer) and (
        not answer.mc_id_array
        or len(answer.mc_id_array) != len(set(answer.mc_id_array))
        or (
            question.question_type == QuestionTypeEnum.MULTIPLE_CHOICE
            and len(answer.mc_id_array) != 1
        )
    ):
        return ValidationResult(False, "Invalid choice answer.", code=422)
    if isinstance(answer, DateAnswer):
        try:
            int(answer.date)
        except ValueError:
            return ValidationResult(False, "Date must be Unix seconds.", code=422)
    return ValidationResult(True, "Answer type is valid", code=None)


def validate_form_answers(
    answers: list[FormAnswerBase], form_template_id: str
) -> ValidationResult:
    """
    Utility to validate the answers of a form submission for
    the following:
    - `question_id` must be valid and must belong to the correct form_template
    - each answer must meet the constraints of it's corresponding question
    (e.g. `num_min`, `num_max`, `string_max_length`, etc.)
    - if `question_type` is multiple choise or multiple select, the selected options must exist
    """
    form_template = crud.read(FormTemplateOrmV2, id=form_template_id)
    questions = {question.id: question for question in form_template.questions}

    for answer in answers:
        question_id = answer.question_id
        if question_id is None:
            return ValidationResult(False, "Answers must have a question_id", code=422)

        question = questions.get(question_id)

        if question is None:
            return ValidationResult(
                False, "One or more questions do not exist", code=404
            )

        if question.required and answer.answer is None:
            return ValidationResult(
                False, "One or more required questions are empty", code=422
            )

        # If question not required, skip validation if answer is empty
        if answer.answer is None:
            continue

        validation = validate_answer_type(question, answer.answer)
        if not validation.ok:
            return validation

        ques_type = question.question_type
        match ques_type:
            case QuestionTypeEnum.INTEGER | QuestionTypeEnum.DECIMAL:
                val = answer.answer.number

                if question.num_min is not None and val < question.num_min:
                    return ValidationResult(
                        False,
                        f"Answer {answer.answer.number} is below the minimum required: {question.num_min}",
                        code=422,
                    )

                if question.num_max is not None and val > question.num_max:
                    return ValidationResult(
                        False,
                        f"Answer {answer.answer.number} is above the maximum required: {question.num_max}",
                        code=422,
                    )

            case QuestionTypeEnum.STRING:
                val = answer.answer.text

                if (
                    question.string_max_length is not None
                    and len(val) > question.string_max_length
                ):
                    return ValidationResult(
                        False,
                        f"Answer text exceeds the max length of {question.string_max_length} characters",
                        code=422,
                    )

            case QuestionTypeEnum.MULTIPLE_CHOICE | QuestionTypeEnum.MULTIPLE_SELECT:
                selected_indices = answer.answer.mc_id_array

                question_mc_options = json.loads(
                    question.mc_options
                )  # list of string_ids
                total_options = len(question_mc_options)

                # validate indices are in range
                for idx in selected_indices:
                    if idx < 0 or idx >= total_options:
                        return ValidationResult(
                            False,
                            f"Selected option {idx} is invalid. MC options only have indices 0 to {total_options - 1}.",
                            code=422,
                        )

            case QuestionTypeEnum.DATE | QuestionTypeEnum.DATETIME:
                val = answer.answer.date

                if isinstance(val, str):
                    val = int(val)

                now = commonUtil.get_current_time()
                if (
                    question.allow_past_dates is not None
                    and question.allow_past_dates == False
                    and val < now
                ):
                    return ValidationResult(
                        False, "Past dates are not allowed", code=422
                    )

                if (
                    question.allow_future_dates is not None
                    and question.allow_future_dates == False
                    and val > now
                ):
                    return ValidationResult(
                        False, "Future dates are not allowed", code=422
                    )

            case QuestionTypeEnum.TIME:
                if (
                    re.fullmatch(r"([01][0-9]|2[0-3]):[0-5][0-9]", answer.answer.time)
                    is None
                ):
                    return ValidationResult(
                        False, "Time must use HH:mm between 00:00 and 23:59", code=422
                    )

                if not -720 <= answer.answer.offset <= 840:
                    return ValidationResult(
                        False, "Offset must be between -720 and 840 minutes", code=422
                    )

            case _:
                return ValidationResult(
                    False, f"Question type '{ques_type}' not supported", code=422
                )

    return ValidationResult(True, "Answers are all valid", code=None)


def get_missing_required_question(
    questions: list[FormQuestionTemplateOrmV2], answers: list[FormAnswerBase]
) -> FormQuestionTemplateOrmV2 | None:
    """Return the first visible required question that has no answer."""
    answered_ids = {answer.question_id for answer in answers}
    for question in questions:
        if (
            question.required
            and question.id not in answered_ids
            and is_question_visible(question, questions, answers)
        ):
            return question
    return None


def validate_replacement_answers(
    form: FormSubmissionOrmV2, answers: list[ReplacementFormAnswer]
) -> ValidationResult:
    """Validate a complete set before changing any persisted answers."""
    template = crud.read(FormTemplateOrmV2, id=form.form_template_id)
    questions = {question.id: question for question in template.questions}
    existing_answers_by_question_id = {
        answer.question_id: json.loads(answer.answer) for answer in form.answers
    }
    if get_missing_required_question(template.questions, answers) is not None:
        return ValidationResult(
            False, "Missing answer for required question.", code=422
        )

    changed_answers = []
    for form_answer in answers:
        question = questions.get(form_answer.question_id)
        if question is None:
            return ValidationResult(
                False, "Question does not belong to this template.", code=422
            )
        answer = form_answer.answer
        if question.question_type in (
            QuestionTypeEnum.DATE,
            QuestionTypeEnum.DATETIME,
        ) and isinstance(answer, DateAnswer):
            # An unchanged historical date must not block edits to another question.
            existing_answer = existing_answers_by_question_id.get(
                form_answer.question_id, {}
            )
            if existing_answer.get("date") == answer.date:
                continue
        changed_answers.append(
            FormAnswerBase(question_id=form_answer.question_id, answer=answer)
        )
    validation = validate_form_answers(changed_answers, form.form_template_id)
    if not validation.ok:
        return validation

    return validate_question_rules(
        form.form_template_id,
        {a.question_id: a.answer.model_dump() for a in answers},
        reference_time=form.date_submitted,
    )


def check_name_conflict(
    english_name: str, exclude_string_id: str | None = None
) -> bool:
    """
    Check if a FormClassification with the same English name exists.
    :param english_name: English text to check
    :param exclude_string_id: string_id to ignore (used for PUT)
    :raises: abort(409) if conflict exists
    """
    existing_langs = crud.read_all(LangVersionOrmV2, lang="English", text=english_name)

    for existing_lang in existing_langs:
        if exclude_string_id and existing_lang.string_id == exclude_string_id:
            continue

        fc = crud.read(FormClassificationOrmV2, name_string_id=existing_lang.string_id)
        if fc:
            return True

    return False


def handle_model_existence(
    new_template: bool,
    classification_dict: FormClassification,
    version: int,
    english_name: str,
) -> tuple[bool, FormClassificationOrmV2]:
    """Validate classification/version conflicts and return archiving flag and existing classification."""
    # Boolean to check whether to archive an existing form template version
    archive_previous_template: bool = False
    existing_classification = None

    # Case where user is creating a new form template
    if new_template:
        # Check whether an existing classification with the english_name exists
        if not english_name:
            raise ValueError("Form template must have an english lanuage version.")

        exists = check_name_conflict(english_name)
        if exists:
            raise ValueError(
                f"Form Classification with name {english_name} already exists."
            )
    else:
        existing_classification = crud.read(
            FormClassificationOrmV2, id=classification_dict.get("id")
        )
        existing_template = crud.read(
            FormTemplateOrmV2,
            form_classification_id=classification_dict.get("id"),
            version=version,
        )
        if existing_template:
            raise ValueError(
                f"Form Template with version V{version} already exists - change the version to upload."
            )
        archive_previous_template = True

    return archive_previous_template, existing_classification


def _extend_lang_version(
    translations: MultiLangText, string_id: str, new_template: bool = True
) -> list[LangVersionOrmV2]:
    """Create or update LangVersionOrmV2 rows for each language in the translations map."""
    new_lang_versions = []

    for lang, text in translations.items():
        lang = lang.capitalize()

        existing = None
        if not new_template:
            existing = crud.read(LangVersionOrmV2, string_id=string_id, lang=lang)

        if existing:
            # update existing translation
            existing.text = text
            crud.db_session.add(existing)
        else:
            # create new translation
            new_lang_versions.append(
                LangVersionOrmV2(
                    string_id=string_id,
                    lang=lang,
                    text=text,
                ),
            )

    return new_lang_versions


def get_new_lang_versions_and_questions(
    classification_dict: FormClassification,
    new_template: bool,
    questions: list[FormTemplateUploadQuestion],
):
    """Build lists of new LangVersionOrmV2 rows and question dicts from a classification and question list."""
    new_lang_versions = []
    new_questions = []

    for lang_key, text in classification_dict.get("name").items():
        existing = None
        if not new_template:
            existing = crud.read(
                LangVersionOrmV2,
                string_id=classification_dict.get("name_string_id"),
                lang=lang_key.capitalize(),
            )
        if existing:
            # update existing translation
            existing.text = text
            crud.db_session.add(existing)
        else:
            # create new translation
            lang_version = LangVersionOrmV2(
                string_id=classification_dict.get("name_string_id"),
                lang=lang_key.capitalize(),
                text=text,
            )
            new_lang_versions.append(lang_version)

    for question in questions:
        question_text = question.get("question_text")
        question.pop("question_text")

        mc_opts = question.get("mc_options", [])
        question["mc_options"] = json.dumps([opt.get("string_id") for opt in mc_opts])

        new_questions.append(question)

        q_string_id = question.get("question_string_id")
        new_lang_versions.extend(
            _extend_lang_version(question_text, q_string_id, new_template)
        )

        for opt in mc_opts:
            opt_string_id = opt.get("string_id")
            new_lang_versions.extend(
                _extend_lang_version(
                    opt.get("translations"), opt_string_id, new_template
                )
            )

    return new_questions, new_lang_versions


def attach_questions(submission: FormSubmissionOrmV2) -> list[AnswerWithQuestion]:
    """Attach question metadata to each answer in a form submission and return the enriched list."""
    # Local import to avoid a circular import: orm_serializer.forms imports
    # filter_template_questions_orm from this module.
    from data import orm_serializer

    answers = [
        FormAnswer(**(orm_serializer.marshal(answer))) for answer in submission.answers
    ]
    form_template = crud.read(FormTemplateOrmV2, id=submission.form_template_id)
    questions = {question.id: question for question in form_template.questions}

    answers_list: list[AnswerWithQuestion] = []
    for answer in answers:
        question = questions.get(answer.question_id)
        # Handle case where question_id doesn't exist (shouldn't happen with valid data)
        if question is None:
            raise ValueError("Question doesn't exist for one or more answers")

        raw_mc = question.mc_options or "[]"
        mc_ids = json.loads(raw_mc)

        answer_w_ques = AnswerWithQuestion(
            id=answer.id,
            form_submission_id=answer.form_submission_id,
            question_id=answer.question_id,
            answer=answer.answer,
            question_type=question.question_type,
            order=question.order,
            question_text=resolve_string_text(
                question.question_string_id, submission.lang or "English"
            ),
            mc_options=[
                resolved
                for mc in mc_ids
                if (resolved := resolve_string_text(mc, submission.lang or "English"))
                is not None
            ],
        )

        answers_list.append(answer_w_ques)

    return answers_list


def upsert_multilang_versions(name_string_id: str, name_map: dict[str, str]):
    """
    Create or update LangVersionOrmV2 rows for all languages in name_map.
    :param name_string_id: shared string_id for this multilingual bundle
    :param name_map: dict of language -> text
    """
    for lang_key, text in name_map.items():
        lang = lang_key.strip().title()

        lv: LangVersionOrmV2 = crud.read(
            LangVersionOrmV2, string_id=name_string_id, lang=lang
        )
        if lv:
            lv.text = text  # update existing
        else:
            lv = LangVersionOrmV2(string_id=name_string_id, lang=lang, text=text)
            crud.create(lv)


def fetch_form_or_404(form_id: str) -> FormSubmissionOrmV2:
    """
    Fetch a form or raise a 404 if not found.
    Intended for use inside Flask endpoint handlers.
    """
    form = crud.read(FormSubmissionOrmV2, id=form_id)
    if form is None:
        commonUtil.abort_not_found(FORM_NOT_FOUND_MSG.format(form_id))

    return form


def _whole_years_between(start_ts: int, end_ts: int) -> int:
    """Completed years between two Unix timestamps"""
    start = datetime.fromtimestamp(start_ts, tz=timezone.utc).date()
    end = datetime.fromtimestamp(end_ts, tz=timezone.utc).date()
    years = end.year - start.year

    # round year down
    if (end.month, end.day) < (start.month, start.day):
        years -= 1
    return years


def validate_question_rules(
    form_template_id: str,
    answers_by_question_id: dict[str, dict],
    reference_time: int,
) -> ValidationResult:
    """
    Check cross-question validation rules against a complete answer set.

    `answers_by_question_id` maps question id -> answer dict
    (e.g. {"number": 20} or {"date": "1700000000"}).
    `reference_time` is the "as of" time for age rules: now for a new
    submission, the original submission time for edits.

    Rules whose answers are missing are skipped; `required` handles absence.
    """
    form_template = crud.read(FormTemplateOrmV2, id=form_template_id)
    questions = form_template.questions
    by_user_id = {q.user_question_id: q for q in questions if q.user_question_id}

    for question in questions:
        rules = json.loads(question.validation_rules or "[]")
        own_answer = answers_by_question_id.get(question.id)
        if not rules or own_answer is None:
            continue

        for rule in rules:
            other_question = by_user_id.get(rule["other_user_question_id"])
            if other_question is None:
                continue  # rejected at upload; guard against old data
            other_answer = answers_by_question_id.get(other_question.id)
            if other_answer is None:
                continue

            match rule["type"]:
                case "AGE_MATCHES_DATE":
                    age = own_answer.get("number")
                    dob = other_answer.get("date")
                    if age is None or dob is None:
                        continue
                    expected = _whole_years_between(int(dob), reference_time)
                    if abs(age - expected) > rule.get("tolerance", 0):
                        return ValidationResult(
                            False,
                            rule.get("message")
                            or f"Age {int(age)} does not match date of birth "
                            f"(expected {expected}).",
                            code=422,
                        )
                case _:
                    # unknown type means code and data are out of sync
                    return ValidationResult(
                        False,
                        f"Unsupported validation rule '{rule['type']}'.",
                        code=422,
                    )

    return ValidationResult(True, "Validation rules passed", code=None)
