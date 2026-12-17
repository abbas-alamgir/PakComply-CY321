"""
Questionnaire service (BUILD_SPEC Section 8.2 and 6.3).

Answers become TestResults (source ``questionnaire``):

    yes     -> pass, or needs_evidence when evidence is required and none is attached
    partial -> partial
    no      -> fail
    na      -> not_applicable (a comment is required)

Views call these functions; they hold no request logic.
"""
from __future__ import annotations

from collections import OrderedDict
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone

from apps.core.conditions import scoping_context

from .models import Answer, Assessment, Framework, Question, TestResult

FRAMEWORK_CODE = 'PDPB-2023'
MAX_TEXT_ANSWER = 2000


class QuestionnaireError(Exception):
    """A request the questionnaire cannot accept. ``field`` names the input at fault."""

    def __init__(self, message: str, field: str | None = None, code: str = 'invalid'):
        self.message = message
        self.field = field
        self.code = code
        super().__init__(message)


# ---------------------------------------------------------------------------
# Answer -> result
# ---------------------------------------------------------------------------

def result_for_answer(question: Question, answer: Answer) -> str:
    """The TestResult status for one answer."""
    if question.answer_type != 'yes_no_partial_na':
        # Free-form answers are information, not a pass or fail on their own.
        return 'pass' if answer.value.strip() else 'needs_evidence'
    value = answer.value
    if value == 'yes':
        if question.evidence_required and not answer.evidence.exists():
            return 'needs_evidence'
        return 'pass'
    return {'partial': 'partial', 'no': 'fail', 'na': 'not_applicable'}[value]


def clean_value(question: Question, value, comment: str) -> str:
    """Validate an answer value for the question's type. Returns the value to store."""
    if value is None or (isinstance(value, str) and not value.strip()):
        raise QuestionnaireError('Choose an answer.', field='value')
    if question.answer_type == 'yes_no_partial_na':
        value = str(value).strip().lower()
        if value not in Answer.YES_NO_VALUES:
            raise QuestionnaireError('Answer must be yes, no, partial or na.', field='value')
        if value == 'na' and not comment.strip():
            raise QuestionnaireError('Explain why this question does not apply to you.', field='comment')
        return value
    if question.answer_type == 'number':
        try:
            number = Decimal(str(value).strip())
        except InvalidOperation as exc:
            raise QuestionnaireError('Enter a number.', field='value') from exc
        if not number.is_finite():
            raise QuestionnaireError('Enter a number.', field='value')
        return str(number)
    if question.answer_type == 'choice':
        value = str(value)
        if value not in question.choices:
            raise QuestionnaireError('Choose one of the listed options.', field='value')
        return value
    value = str(value).strip()
    if len(value) > MAX_TEXT_ANSWER:
        raise QuestionnaireError(f'Use {MAX_TEXT_ANSWER} characters or fewer.', field='value')
    return value


# ---------------------------------------------------------------------------
# Which questions apply
# ---------------------------------------------------------------------------

def applicable_questions(tenant, framework: Framework) -> list[Question]:
    questions = (
        Question.objects.filter(framework=framework, active=True)
        .prefetch_related('requirements')
        .order_by('order', 'code')
    )
    return [q for q in questions if q.is_applicable_to_tenant(tenant)]


def progress(questions: list[Question], answers: dict[str, Answer]) -> dict:
    """Answered / total, overall and per group, in questionnaire order."""
    groups: OrderedDict[str, dict] = OrderedDict()
    labels = dict(Question.GROUP_CHOICES)
    for q in questions:
        g = groups.setdefault(q.group, {'group': q.group, 'label': labels[q.group], 'total': 0, 'answered': 0})
        g['total'] += 1
        if q.code in answers:
            g['answered'] += 1
    for g in groups.values():
        g['percent'] = round(100 * g['answered'] / g['total']) if g['total'] else 0
    total = sum(g['total'] for g in groups.values())
    answered = sum(g['answered'] for g in groups.values())
    return {
        'total': total,
        'answered': answered,
        'percent': round(100 * answered / total) if total else 0,
        'groups': list(groups.values()),
    }


# ---------------------------------------------------------------------------
# Assessments
# ---------------------------------------------------------------------------

def current_framework() -> Framework:
    framework = Framework.objects.filter(code=FRAMEWORK_CODE).first()
    if framework is None:
        raise QuestionnaireError(
            'The rulebook has not been loaded. Ask your administrator to run "manage.py load_rulebook".',
            code='rulebook_not_loaded',
        )
    return framework


@transaction.atomic
def start_assessment(tenant, user) -> Assessment:
    """
    Start a new assessment. Only one may be in progress. Answers from the last
    completed assessment are copied, so the user only revisits what changed.
    """
    if not tenant.onboarded_at:
        raise QuestionnaireError('Answer the scoping questions before starting an assessment.',
                                 code='onboarding_required')
    if Assessment.objects.for_tenant(tenant).filter(status='in_progress').exists():
        raise QuestionnaireError('An assessment is already in progress. Finish it before starting another.',
                                 code='assessment_in_progress')
    framework = current_framework()
    previous = Assessment.objects.for_tenant(tenant).filter(status='completed').order_by('-completed_at').first()
    assessment = Assessment.objects.create(
        tenant=tenant,
        framework=framework,
        framework_version=framework.version,
        scope_snapshot_json=scoping_context(tenant),
        created_by=user,
    )
    if previous is not None:
        for old in previous.answers.select_related('question').filter(question__active=True):
            answer = Answer.objects.create(
                tenant=tenant, assessment=assessment, question=old.question, value=old.value,
                comment=old.comment, answered_by=old.answered_by, answered_at=old.answered_at,
            )
            answer.evidence.set(old.evidence.all())
            _write_result(assessment, old.question, answer)
    return assessment


def ensure_open(assessment: Assessment) -> None:
    if assessment.status != 'in_progress':
        raise QuestionnaireError('This assessment is completed and can no longer change.',
                                 code='assessment_completed')


@transaction.atomic
def save_answer(assessment: Assessment, question: Question, value, comment: str, user) -> Answer:
    ensure_open(assessment)
    if not question.active or question.framework_id != assessment.framework_id:
        raise QuestionnaireError('This question is not part of the assessment.', code='question_not_found')
    if not question.is_applicable_to_tenant(assessment.tenant):
        raise QuestionnaireError('This question does not apply to your organisation.', code='question_not_applicable')
    comment = (comment or '').strip()
    stored = clean_value(question, value, comment)
    answer, _ = Answer.objects.update_or_create(
        assessment=assessment, question=question,
        defaults={'tenant': assessment.tenant, 'value': stored, 'comment': comment,
                  'answered_by': user, 'answered_at': timezone.now()},
    )
    _write_result(assessment, question, answer)
    return answer


def _write_result(assessment: Assessment, question: Question, answer: Answer) -> TestResult:
    status = result_for_answer(question, answer)
    result, _ = TestResult.objects.update_or_create(
        tenant=assessment.tenant, assessment=assessment, test=question.test, source='questionnaire',
        defaults={
            'status': status,
            'evaluated_at': timezone.now(),
            'framework_version': assessment.framework_version,
            'detail_json': {'question': question.code, 'value': answer.value, 'comment': answer.comment},
        },
    )
    return result


@transaction.atomic
def complete_assessment(assessment: Assessment) -> Assessment:
    """Freeze the assessment. Scoring (readiness, weighted score) comes with the rule engine in Phase 2."""
    ensure_open(assessment)
    assessment.status = 'completed'
    assessment.completed_at = timezone.now()
    assessment.save(update_fields=['status', 'completed_at', 'updated_at'])
    return assessment
