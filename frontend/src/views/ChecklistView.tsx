import React from 'react';
import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { resultsApi } from '../api/compliance';
import { toProblem } from '../api/http';
import { PageHeader } from '../components/PageHeader';
import { DisclaimerNotice } from '../components/DisclaimerNotice';
import { ErrorState } from '../components/ErrorState';
import { TableSkeleton } from '../components/Skeleton';
import { ResultBadge } from '../components/ResultBadge';
import ui from '../styles/ui.module.css';
import styles from './GapsView.module.css';

export const ChecklistView: React.FC = () => {
  const { t, i18n } = useTranslation();
  const query = useQuery({ queryKey: ['checklist'], queryFn: resultsApi.getChecklist });
  const data = query.data;

  return (
    <div className={ui.page}>
      <PageHeader
        title={t('checklist.title', 'Checklist')}
        description={t(
          'checklist.description',
          'The controls that cover the rules that apply to you, grouped by area, with owners, due dates and evidence.',
        )}
      />
      <DisclaimerNotice />
      {query.isPending && <TableSkeleton rows={8} />}
      {query.isError && (
        <ErrorState
          message={
            toProblem(query.error).status === 403
              ? t('checklist.noAccess', 'Your role cannot view the checklist.')
              : toProblem(query.error).message
          }
        />
      )}
      {data && !data.evaluated && (
        <p className={ui.quietNotice} role="note">
          {t('checklist.notEvaluated', 'Evaluate your assessment on the Findings page to see each control’s status.')}
        </p>
      )}
      {data?.groups.map((g) => (
        <section key={g.area} className={styles.section} aria-labelledby={`area-${g.area}`}>
          <h2 id={`area-${g.area}`} className={ui.sectionTitle}>
            {t(`area.${g.area}`, g.area)}
          </h2>
          <div className={ui.tableCard}>
            <table className={ui.table}>
              <thead>
                <tr>
                  <th scope="col">{t('checklist.control', 'Control')}</th>
                  <th scope="col">{t('findings.status', 'Status')}</th>
                  <th scope="col">{t('findings.owner', 'Owner')}</th>
                  <th scope="col">{t('findings.due', 'Due')}</th>
                  <th scope="col">{t('checklist.evidence', 'Evidence')}</th>
                </tr>
              </thead>
              <tbody>
                {g.controls.map((c) => (
                  <tr key={c.code}>
                    <td className={styles.wide}>
                      <span className={ui.code}>{c.code}</span>
                      <div className={ui.cellTitle}>{c.name}</div>
                      <div className={ui.cellMeta}>{c.requirement_ids.join(', ')}</div>
                    </td>
                    <td>{c.status === 'not_applicable' ? '—' : <ResultBadge status={c.status} />}</td>
                    <td>{c.owner_name || '—'}</td>
                    <td className={ui.numCell}>
                      {c.due_at ? new Date(c.due_at).toLocaleDateString(i18n.language) : '—'}
                    </td>
                    <td className={ui.numCell}>
                      {t('checklist.counts', '{{evidence}} files · {{documents}} documents', {
                        evidence: c.evidence_count,
                        documents: c.document_count,
                      })}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ))}
    </div>
  );
};
