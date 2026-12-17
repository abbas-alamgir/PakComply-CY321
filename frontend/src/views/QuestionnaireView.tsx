import React, { useId, useState } from 'react';
import { Link } from 'react-router-dom';
import * as Tabs from '@radix-ui/react-tabs';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import {
  Assessment,
  AnswerPayload,
  Question,
  QuestionnairePayload,
  YesNoValue,
  complianceApi,
  resultsApi,
} from '../api/compliance';
import { ApiProblem, toProblem } from '../api/http';
import { Role } from '../types';
import { PageHeader } from '../components/PageHeader';
import { DisclaimerNotice } from '../components/DisclaimerNotice';
import { ErrorState } from '../components/ErrorState';
import { TableSkeleton } from '../components/Skeleton';
import { ResultBadge } from '../components/ResultBadge';
import { FormError } from '../auth/forms';
import ui from '../styles/ui.module.css';
import styles from './QuestionnaireView.module.css';

const YES_NO: YesNoValue[] = ['yes', 'partial', 'no', 'na'];

const questionsKey = (assessmentId: string) => ['questionnaire', assessmentId] as const;

/** Put a saved answer into the cached questionnaire, so the page updates without a refetch. */
const mergeAnswer = (data: QuestionnairePayload | undefined, saved: AnswerPayload) =>
  data && {
    progress: saved.progress,
    groups: data.groups.map((g) => ({
      ...g,
      questions: g.questions.map((q) => (q.code === saved.question.code ? saved.question : q)),
    })),
  };

const ProgressBar: React.FC<{ percent: number; label: string }> = ({ percent, label }) => (
  <div
    className={ui.progressTrack}
    role="progressbar"
    aria-label={label}
    aria-valuemin={0}
    aria-valuemax={100}
    aria-valuenow={percent}
  >
    <div className={ui.progressFill} style={{ inlineSize: `${percent}%` }} />
  </div>
);

// ---------------------------------------------------------------------------
// One question
// ---------------------------------------------------------------------------

interface QuestionItemProps {
  question: Question;
  assessmentId: string;
  readOnly: boolean;
  urdu: boolean;
}

const QuestionItem: React.FC<QuestionItemProps> = ({ question, assessmentId, readOnly, urdu }) => {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const id = useId();
  const saved = question.answer;
  // Only unsaved edits live here; otherwise the page shows the server's copy.
  const [draftValue, setDraftValue] = useState<string | null>(null);
  const [draftComment, setDraftComment] = useState<string | null>(null);
  const [showComment, setShowComment] = useState<boolean>(Boolean(saved?.comment) || saved?.value === 'na');
  const [problem, setProblem] = useState<ApiProblem | null>(null);
  const value = draftValue ?? saved?.value ?? '';
  const comment = draftComment ?? saved?.comment ?? '';

  const save = useMutation({
    mutationFn: (input: { value: string; comment: string }) =>
      complianceApi.saveAnswer(assessmentId, question.code, input.value, input.comment),
    onSuccess: (payload) => {
      setProblem(null);
      setDraftValue(null);
      setDraftComment(null);
      queryClient.setQueryData<QuestionnairePayload>(questionsKey(assessmentId), (data) => mergeAnswer(data, payload));
    },
    onError: (err) => {
      setProblem(toProblem(err));
      // Show the server's last saved answer again, with the reason it was refused.
      setDraftValue(null);
    },
  });

  const attach = useMutation({
    mutationFn: (file: File) =>
      resultsApi.uploadEvidence({ file, assessment_id: assessmentId, question_code: question.code }),
    onSuccess: () => {
      setProblem(null);
      queryClient.invalidateQueries({ queryKey: questionsKey(assessmentId) });
      queryClient.invalidateQueries({ queryKey: ['evidence'] });
    },
    onError: (err) => setProblem(toProblem(err)),
  });

  const needsComment = (v: string, c: string) => v === 'na' && !c.trim();

  const onChoose = (v: string) => {
    setDraftValue(v);
    setProblem(null);
    if (needsComment(v, comment)) {
      // "Not applicable" needs a reason: wait for the comment before saving.
      setShowComment(true);
      return;
    }
    save.mutate({ value: v, comment });
  };

  const onCommentBlur = () => {
    if (!value || (comment === (saved?.comment ?? '') && value === (saved?.value ?? ''))) return;
    if (needsComment(value, comment)) return;
    save.mutate({ value, comment });
  };

  const text = urdu ? question.text_ur || question.text_en : question.text_en;
  const help = urdu ? question.help_text_ur || question.help_text_en : question.help_text_en;
  const waitingForReason = needsComment(value, comment) && value !== (saved?.value ?? '');
  const commentError =
    problem?.fields.comment?.[0] ??
    (waitingForReason ? t('questionnaire.naReason', 'Explain why this question does not apply to you, then leave the box to save.') : null);
  const valueError = problem?.fields.value?.[0];
  const generalError = problem && !problem.fields.comment && !problem.fields.value
    ? (problem.fields.file?.[0] ?? problem.message)
    : null;

  const hintId = `${id}-hint`;
  const commentId = `${id}-comment`;
  const commentErrorId = `${id}-comment-error`;

  return (
    <li className={styles.question}>
      <fieldset className={ui.fieldset} disabled={readOnly} aria-describedby={help ? hintId : undefined}>
        <legend className={ui.legend}>
          <span className={styles.questionCode}>{question.code}</span> {text}
        </legend>
        {help && (
          <span id={hintId} className={ui.fieldHint}>
            {help}
          </span>
        )}

        <div className={styles.meta}>
          {question.requirements.map((r) => (
            <Link key={r.id} to={`/rulebook?rule=${encodeURIComponent(r.id)}`} className={ui.tag}>
              {r.ref || r.id}
            </Link>
          ))}
          {question.evidence_required && (
            <span className={ui.tag}>{t('questionnaire.evidenceRequired', 'Evidence required')}</span>
          )}
        </div>

        {question.answer_type === 'yes_no_partial_na' ? (
          <div className={ui.choices}>
            {YES_NO.map((v) => (
              <label key={v} className={ui.choice}>
                <input
                  type="radio"
                  name={`${id}-value`}
                  value={v}
                  checked={value === v}
                  onChange={() => onChoose(v)}
                  className={ui.choiceInput}
                />
                {t(`questionnaire.answers.${v}`)}
              </label>
            ))}
          </div>
        ) : (
          <label className={ui.field}>
            <span className={ui.fieldLabel}>{t('questionnaire.yourAnswer', 'Your answer')}</span>
            <input
              className={ui.input}
              value={value}
              onChange={(e) => setDraftValue(e.target.value)}
              onBlur={() => value.trim() && value !== (saved?.value ?? '') && save.mutate({ value, comment })}
            />
          </label>
        )}
        {valueError && <span className={ui.fieldError}>{valueError}</span>}

        {showComment ? (
          <div className={ui.field}>
            <label htmlFor={commentId} className={ui.fieldLabel}>
              {t('questionnaire.comment', 'Comment')}
            </label>
            <textarea
              id={commentId}
              className={`${ui.textarea} ${styles.comment}`}
              value={comment}
              maxLength={2000}
              onChange={(e) => setDraftComment(e.target.value)}
              onBlur={onCommentBlur}
              aria-invalid={commentError ? true : undefined}
              aria-describedby={commentError ? commentErrorId : undefined}
            />
            {commentError && (
              <span id={commentErrorId} className={ui.fieldError}>
                {commentError}
              </span>
            )}
          </div>
        ) : (
          !readOnly && (
            <button
              type="button"
              className={`${ui.secondaryButton} ${ui.compact} ${styles.addComment}`}
              onClick={() => setShowComment(true)}
            >
              {t('questionnaire.addComment', 'Add a comment')}
            </button>
          )
        )}
      </fieldset>

      {question.evidence_required && saved && !readOnly && (
        <label className={`${ui.field} ${styles.attach}`}>
          <span className={ui.fieldLabel}>
            {saved.result_status === 'needs_evidence'
              ? t('questionnaire.attachNeeded', 'Attach evidence to turn "needs evidence" into a pass')
              : t('questionnaire.attach', 'Attach more evidence')}
          </span>
          <input
            type="file"
            accept=".pdf,.png,.jpg,.jpeg,.docx"
            disabled={attach.isPending}
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) attach.mutate(file);
              e.target.value = '';
            }}
          />
        </label>
      )}

      <div className={styles.status} aria-live="polite">
        {save.isPending || attach.isPending ? (
          <span className={ui.fieldHint}>{t('questionnaire.saving', 'Saving…')}</span>
        ) : (
          saved && <ResultBadge status={saved.result_status} />
        )}
        {generalError && <span className={ui.fieldError}>{generalError}</span>}
      </div>
    </li>
  );
};

// ---------------------------------------------------------------------------
// Page
// ---------------------------------------------------------------------------

interface QuestionnaireViewProps {
  currentRole: Role;
}

export const QuestionnaireView: React.FC<QuestionnaireViewProps> = ({ currentRole }) => {
  const { t, i18n } = useTranslation();
  const queryClient = useQueryClient();
  const canEdit = currentRole === 'admin' || currentRole === 'dpo';
  const urdu = i18n.language === 'ur';
  const [startProblem, setStartProblem] = useState<ApiProblem | null>(null);
  const [confirmComplete, setConfirmComplete] = useState(false);
  const [activeGroup, setActiveGroup] = useState<string | null>(null);

  const assessmentsQuery = useQuery({ queryKey: ['assessments'], queryFn: complianceApi.listAssessments });
  const assessments = assessmentsQuery.data ?? [];
  // Newest first: the one in progress, otherwise the last completed one.
  const current: Assessment | undefined = assessments.find((a) => a.status === 'in_progress') ?? assessments[0];

  const questionsQuery = useQuery({
    queryKey: questionsKey(current?.id ?? ''),
    queryFn: () => complianceApi.getQuestions(current!.id),
    enabled: Boolean(current),
  });

  const start = useMutation({
    mutationFn: complianceApi.startAssessment,
    onSuccess: () => {
      setStartProblem(null);
      queryClient.invalidateQueries({ queryKey: ['assessments'] });
    },
    onError: (err) => setStartProblem(toProblem(err)),
  });

  const complete = useMutation({
    mutationFn: (id: string) => complianceApi.completeAssessment(id),
    onSuccess: () => {
      setConfirmComplete(false);
      queryClient.invalidateQueries({ queryKey: ['assessments'] });
    },
  });

  const header = (
    <PageHeader
      title={t('questionnaire.title', 'Compliance questionnaire')}
      description={t(
        'questionnaire.description',
        'Questions chosen from your scoping answers. Each answer saves as you go and becomes a test result.',
      )}
    />
  );

  if (assessmentsQuery.isPending) {
    return (
      <div className={ui.page}>
        {header}
        <TableSkeleton rows={6} />
      </div>
    );
  }
  if (assessmentsQuery.isError) {
    const problem = toProblem(assessmentsQuery.error);
    return (
      <div className={ui.page}>
        {header}
        <ErrorState
          message={
            problem.status === 403
              ? t('questionnaire.noAccess', 'Your role cannot view the questionnaire.')
              : problem.message
          }
          onRetry={problem.status === 403 ? undefined : () => assessmentsQuery.refetch()}
        />
      </div>
    );
  }

  const startButton = canEdit && (
    <button type="button" className={ui.primaryButton} onClick={() => start.mutate()} disabled={start.isPending}>
      {start.isPending
        ? t('questionnaire.starting', 'Starting…')
        : t('questionnaire.start', 'Start assessment')}
    </button>
  );

  const startError = startProblem && (
    <div className={styles.stack}>
      <FormError message={startProblem.message} />
      {startProblem.code === 'onboarding_required' && (
        <Link to="/onboarding" className={ui.secondaryButton}>
          {t('questionnaire.toOnboarding', 'Answer the scoping questions')}
        </Link>
      )}
    </div>
  );

  if (!current) {
    return (
      <div className={ui.page}>
        {header}
        <DisclaimerNotice />
        <section className={styles.card} aria-labelledby="questionnaire-empty">
          <h2 id="questionnaire-empty" className={styles.cardTitle}>
            {t('questionnaire.emptyTitle', 'No assessment yet')}
          </h2>
          <p className={ui.sectionLead}>
            {canEdit
              ? t('questionnaire.emptyDesc', 'Start an assessment to answer the questions that apply to your organisation.')
              : t('questionnaire.emptyReadOnly', 'An administrator or DPO has not started an assessment yet.')}
          </p>
          {startError}
          {startButton && <div className={styles.actions}>{startButton}</div>}
        </section>
      </div>
    );
  }

  const completed = current.status === 'completed';
  const readOnly = !canEdit || completed;
  const payload = questionsQuery.data;
  const groups = payload?.groups ?? [];
  const progressByGroup = new Map(payload?.progress.groups.map((g) => [g.group, g]) ?? []);
  const selected = activeGroup && groups.some((g) => g.group === activeGroup) ? activeGroup : groups[0]?.group;

  return (
    <div className={ui.page}>
      {header}
      <DisclaimerNotice />

      <section className={styles.card} aria-labelledby="questionnaire-status">
        <div className={ui.toolbar}>
          <div className={styles.stack}>
            <h2 id="questionnaire-status" className={styles.cardTitle}>
              {completed
                ? t('questionnaire.completedTitle', 'Assessment completed')
                : t('questionnaire.inProgressTitle', 'Assessment in progress')}
            </h2>
            <p className={ui.fieldHint}>
              {t('questionnaire.meta', 'Started {{date}} by {{name}} · rulebook {{version}}', {
                date: new Date(current.started_at).toLocaleDateString(i18n.language),
                name: current.created_by_name,
                version: current.framework_version,
              })}
            </p>
          </div>
          {!completed && canEdit && !confirmComplete && (
            <button type="button" className={ui.secondaryButton} onClick={() => setConfirmComplete(true)}>
              {t('questionnaire.complete', 'Complete assessment')}
            </button>
          )}
          {completed && startButton}
        </div>

        {payload && (
          <div className={styles.stack}>
            <p className={styles.progressText}>
              {t('questionnaire.progress', '{{answered}} of {{total}} questions answered ({{percent}}%)', {
                answered: payload.progress.answered,
                total: payload.progress.total,
                percent: payload.progress.percent,
              })}
            </p>
            <ProgressBar
              percent={payload.progress.percent}
              label={t('questionnaire.progressLabel', 'Questionnaire progress')}
            />
          </div>
        )}

        {confirmComplete && (
          <div className={styles.confirm} role="group" aria-labelledby="complete-confirm">
            <p id="complete-confirm">
              {t(
                'questionnaire.confirmComplete',
                'Completing freezes these answers and results. A new assessment starts from a copy of them. Complete it now?',
              )}
            </p>
            <div className={styles.actions}>
              <button
                type="button"
                className={ui.primaryButton}
                onClick={() => complete.mutate(current.id)}
                disabled={complete.isPending}
              >
                {t('questionnaire.completeYes', 'Complete and freeze answers')}
              </button>
              <button type="button" className={ui.secondaryButton} onClick={() => setConfirmComplete(false)}>
                {t('questionnaire.cancel', 'Keep answering')}
              </button>
            </div>
            {complete.isError && <FormError message={toProblem(complete.error).message} />}
          </div>
        )}

        {completed && (
          <p className={ui.quietNotice} role="note">
            {t('questionnaire.frozen', 'This assessment is frozen. Start a new assessment to update your answers.')}
          </p>
        )}
        {!canEdit && !completed && (
          <p className={ui.quietNotice} role="note">
            {t('questionnaire.readOnly', 'Only an administrator or DPO can answer the questionnaire.')}
          </p>
        )}
        {startError}
      </section>

      {questionsQuery.isPending && <TableSkeleton rows={6} />}
      {questionsQuery.isError && (
        <ErrorState message={toProblem(questionsQuery.error).message} onRetry={() => questionsQuery.refetch()} />
      )}

      {payload && groups.length === 0 && (
        <p className={ui.quietNotice} role="note">
          {t('questionnaire.noQuestions', 'No questions apply to your organisation. Check your scoping answers.')}
        </p>
      )}

      {payload && selected && (
        <Tabs.Root
          value={selected}
          onValueChange={setActiveGroup}
          orientation="vertical"
          className={styles.layout}
        >
          <Tabs.List className={styles.groupList} aria-label={t('questionnaire.groupsLabel', 'Question groups')}>
            {groups.map((g) => {
              const p = progressByGroup.get(g.group);
              return (
                <Tabs.Trigger key={g.group} value={g.group} className={styles.groupTab}>
                  <span>{t(`questionnaire.groups.${g.group}`, g.label)}</span>
                  <span className={styles.groupCount}>
                    {p ? `${p.answered}/${p.total}` : ''}
                  </span>
                </Tabs.Trigger>
              );
            })}
          </Tabs.List>

          {groups.map((g) => {
            const p = progressByGroup.get(g.group);
            return (
              <Tabs.Content key={g.group} value={g.group} className={styles.groupPanel}>
                <div className={styles.groupHeader}>
                  <h2 className={styles.cardTitle}>{t(`questionnaire.groups.${g.group}`, g.label)}</h2>
                  {p && (
                    <span className={ui.fieldHint}>
                      {t('questionnaire.groupProgress', '{{percent}}% complete', { percent: p.percent })}
                    </span>
                  )}
                </div>
                <ol className={styles.questions}>
                  {g.questions.map((q) => (
                    <QuestionItem
                      key={q.code}
                      question={q}
                      assessmentId={current.id}
                      readOnly={readOnly}
                      urdu={urdu}
                    />
                  ))}
                </ol>
              </Tabs.Content>
            );
          })}
        </Tabs.Root>
      )}
    </div>
  );
};
