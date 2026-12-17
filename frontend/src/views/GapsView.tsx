import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { Task, TaskStatus, complianceApi, resultsApi } from '../api/compliance';
import { toProblem } from '../api/http';
import { Role } from '../types';
import { PageHeader } from '../components/PageHeader';
import { DisclaimerNotice } from '../components/DisclaimerNotice';
import { ErrorState } from '../components/ErrorState';
import { EmptyState } from '../components/EmptyState';
import { TableSkeleton } from '../components/Skeleton';
import { ResultBadge } from '../components/ResultBadge';
import { FormError } from '../auth/forms';
import ui from '../styles/ui.module.css';
import styles from './GapsView.module.css';

const TASK_STATUSES: TaskStatus[] = ['open', 'in_progress', 'done'];

const date = (iso: string | null, lang: string) => (iso ? new Date(iso).toLocaleDateString(lang) : '—');

const TaskRow: React.FC<{ task: Task; canMove: boolean }> = ({ task, canMove }) => {
  const { t, i18n } = useTranslation();
  const queryClient = useQueryClient();
  const update = useMutation({
    mutationFn: (status: TaskStatus) => resultsApi.updateTask(task.id, { status }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['tasks'] }),
  });
  return (
    <tr>
      <td className={styles.wide}>
        <div className={ui.cellTitle}>{task.title}</div>
        {task.description && <div className={ui.cellMeta}>{task.description}</div>}
        {update.isError && <span className={ui.fieldError}>{toProblem(update.error).message}</span>}
      </td>
      <td>{task.assignee_name || t('findings.unassigned', 'Unassigned')}</td>
      <td className={ui.numCell}>{date(task.due_at, i18n.language)}</td>
      <td>{t(`findings.priority.${task.priority}`, task.priority)}</td>
      <td>
        {canMove && task.status !== 'accepted_risk' ? (
          <select
            className={`${ui.select} ${ui.compact}`}
            value={task.status}
            aria-label={t('findings.taskStatusFor', 'Status of {{title}}', { title: task.title })}
            onChange={(e) => update.mutate(e.target.value as TaskStatus)}
            disabled={update.isPending}
          >
            {TASK_STATUSES.map((s) => (
              <option key={s} value={s}>
                {t(`findings.taskStatus.${s}`)}
              </option>
            ))}
          </select>
        ) : (
          t(`findings.taskStatus.${task.status}`)
        )}
      </td>
    </tr>
  );
};

interface GapsViewProps {
  currentRole: Role;
  currentUserId: string;
}

export const GapsView: React.FC<GapsViewProps> = ({ currentRole, currentUserId }) => {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const isLead = currentRole === 'admin' || currentRole === 'dpo';
  const canReadFindings = currentRole !== 'employee';
  const [summary, setSummary] = useState<string | null>(null);

  const assessmentsQuery = useQuery({
    queryKey: ['assessments'],
    queryFn: complianceApi.listAssessments,
    enabled: canReadFindings,
  });
  const assessments = assessmentsQuery.data ?? [];
  const current = assessments.find((a) => a.status === 'in_progress') ?? assessments[0];

  const findingsQuery = useQuery({
    queryKey: ['findings', current?.id],
    queryFn: () => resultsApi.getFindings(current!.id),
    enabled: Boolean(current),
  });
  const tasksQuery = useQuery({ queryKey: ['tasks'], queryFn: resultsApi.listTasks });

  const evaluate = useMutation({
    mutationFn: () => resultsApi.evaluate(current!.id),
    onSuccess: (s) => {
      setSummary(
        t('findings.evaluated', '{{findings}} rules checked: {{failing}} failing, {{tasks}} new tasks.', {
          findings: s.findings,
          failing: s.failing,
          tasks: s.tasks_created,
        }),
      );
      ['findings', 'assessments', 'tasks', 'checklist'].forEach((key) =>
        queryClient.invalidateQueries({ queryKey: [key] }),
      );
    },
  });

  const findings = findingsQuery.data ?? [];
  const tasks = tasksQuery.data ?? [];
  const pct = (v: string | null | undefined) => (v == null ? '—' : `${Math.round(Number(v))}%`);

  return (
    <div className={ui.page}>
      <PageHeader
        title={t('findings.title', 'Findings and tasks')}
        description={t(
          'findings.description',
          'Gaps ranked by risk, with what to do about each one. Evaluate again after answering questions or uploading evidence.',
        )}
        actions={
          isLead &&
          current?.status === 'in_progress' && (
            <button type="button" className={ui.primaryButton} onClick={() => evaluate.mutate()} disabled={evaluate.isPending}>
              {evaluate.isPending ? t('findings.evaluating', 'Evaluating…') : t('findings.evaluate', 'Evaluate now')}
            </button>
          )
        }
      />
      <DisclaimerNotice />
      {summary && (
        <p className={ui.successNotice} role="status">
          {summary}
        </p>
      )}
      {evaluate.isError && <FormError message={toProblem(evaluate.error).message} />}

      {canReadFindings && (
        <>
          {assessmentsQuery.isError && <ErrorState message={toProblem(assessmentsQuery.error).message} />}
          {assessmentsQuery.isSuccess && !current && (
            <EmptyState
              title={t('findings.noAssessment', 'No assessment yet')}
              description={t('findings.noAssessmentDesc', 'Start the questionnaire, then evaluate it to see your gaps.')}
            />
          )}
          {current && (
            <section className={styles.scores} aria-label={t('findings.scoresLabel', 'Scores')}>
              <div className={styles.score}>
                <span className={styles.scoreValue}>{pct(current.readiness_pct)}</span>
                <span className={ui.fieldHint}>{t('findings.readiness', 'Readiness: applicable rules passing')}</span>
              </div>
              <div className={styles.score}>
                <span className={styles.scoreValue}>{pct(current.weighted_score)}</span>
                <span className={ui.fieldHint}>{t('findings.weighted', 'Risk-weighted score')}</span>
              </div>
              <div className={styles.score}>
                <span className={styles.scoreValue}>{findings.length}</span>
                <span className={ui.fieldHint}>{t('findings.open', 'Open findings')}</span>
              </div>
            </section>
          )}

          {findingsQuery.isPending && current && <TableSkeleton rows={6} />}
          {findingsQuery.isSuccess && findings.length === 0 && (
            <EmptyState
              title={t('findings.emptyTitle', 'No findings yet')}
              description={
                current?.readiness_pct == null
                  ? t('findings.notEvaluated', 'Evaluate the assessment to rank your gaps.')
                  : t('findings.allPassing', 'Every applicable rule is passing.')
              }
            />
          )}
          {findings.length > 0 && (
            <section className={styles.section} aria-labelledby="findings-heading">
              <h2 id="findings-heading" className={ui.sectionTitle}>
                {t('findings.ranked', 'Ranked findings')}
              </h2>
              <div className={ui.tableCard}>
                <table className={ui.table}>
                  <thead>
                    <tr>
                      <th scope="col">{t('findings.rule', 'Rule')}</th>
                      <th scope="col">{t('findings.status', 'Status')}</th>
                      <th scope="col">{t('findings.risk', 'Risk')}</th>
                      <th scope="col">{t('findings.whatToDo', 'What to do')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {findings.map((f) => (
                      <tr key={f.id}>
                        <td className={styles.ruleCell}>
                          <Link to={`/rulebook?rule=${encodeURIComponent(f.requirement_id)}`} className={ui.code}>
                            {f.requirement_id}
                          </Link>
                          <div className={ui.cellTitle}>{f.title}</div>
                          <div className={ui.cellMeta}>{f.ref}</div>
                        </td>
                        <td>
                          <ResultBadge status={f.status} />
                          {f.mismatch && (
                            <div>
                              <span className={ui.tag}>{t('findings.mismatch', 'Answer contradicts a check')}</span>
                            </div>
                          )}
                        </td>
                        <td className={ui.numCell}>
                          <div>{f.risk_score}</div>
                          <span className={ui.tag}>{t(`findings.band.${f.risk_band}`, f.risk_band)}</span>
                        </td>
                        <td className={styles.wide}>
                          {f.recommendation ? (
                            <>
                              <div>{f.recommendation.text}</div>
                              <div className={ui.cellMeta}>
                                {t('findings.recMeta', '{{priority}} · fix within {{days}} days · {{ref}}', {
                                  priority: f.recommendation.priority.toUpperCase(),
                                  days: f.recommendation.suggested_due_days,
                                  ref: f.recommendation.bill_reference,
                                })}
                              </div>
                            </>
                          ) : (
                            <span className={ui.cellMeta}>—</span>
                          )}
                          {f.rationale && <div className={ui.cellMeta}>{f.rationale}</div>}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}
        </>
      )}

      <section className={styles.section} aria-labelledby="tasks-heading">
        <h2 id="tasks-heading" className={ui.sectionTitle}>
          {currentRole === 'employee' ? t('findings.myTasks', 'My tasks') : t('findings.tasks', 'Remediation tasks')}
        </h2>
        {tasksQuery.isError && <ErrorState message={toProblem(tasksQuery.error).message} />}
        {tasksQuery.isSuccess && tasks.length === 0 && (
          <p className={ui.quietNotice}>{t('findings.noTasks', 'No tasks. Failing findings create them automatically.')}</p>
        )}
        {tasks.length > 0 && (
          <div className={ui.tableCard}>
            <table className={ui.table}>
              <thead>
                <tr>
                  <th scope="col">{t('findings.task', 'Task')}</th>
                  <th scope="col">{t('findings.owner', 'Owner')}</th>
                  <th scope="col">{t('findings.due', 'Due')}</th>
                  <th scope="col">{t('findings.priorityLabel', 'Priority')}</th>
                  <th scope="col">{t('findings.status', 'Status')}</th>
                </tr>
              </thead>
              <tbody>
                {tasks.map((task) => (
                  <TaskRow
                    key={task.id}
                    task={task}
                    canMove={isLead || (currentRole !== 'auditor' && task.assignee === currentUserId)}
                  />
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
};
