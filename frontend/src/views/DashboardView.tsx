import React from 'react';
import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { Bar, BarChart, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { reportingApi, type ResultStatus } from '../api/reporting';
import { toProblem } from '../api/http';
import { PageHeader } from '../components/PageHeader';
import { DisclaimerNotice } from '../components/DisclaimerNotice';
import { ErrorState } from '../components/ErrorState';
import { TableSkeleton } from '../components/Skeleton';
import { ResultBadge } from '../components/ResultBadge';
import { ClockBar } from '../components/ClockBar';
import { chartTheme } from '../styles/chartTheme';
import ui from '../styles/ui.module.css';
import styles from './DashboardView.module.css';

const STATUSES: ResultStatus[] = ['fail', 'partial', 'needs_evidence', 'pending_commission', 'pass'];

export const DashboardView: React.FC = () => {
  const { t } = useTranslation();
  const query = useQuery({ queryKey: ['dashboard'], queryFn: reportingApi.getDashboard });
  const d = query.data;
  const statusLabel = (s: string) => t(`result.${s}`, s.replace(/_/g, ' '));
  const chart = d?.by_chapter.map((c) => ({ area: t(`area.${c.area}`, c.area), ...c.counts })) ?? [];
  return (
    <div className={ui.page}>
      <PageHeader title={t('dashboard.title', 'Dashboard')}
        description={t('dashboard.description', 'Your readiness against the draft Bill, top risks and open deadlines.')} />
      <DisclaimerNotice />
      {query.isPending && <TableSkeleton rows={6} />}
      {query.isError && <ErrorState message={toProblem(query.error).status === 403
        ? t('dashboard.noAccess', 'Your role cannot view the dashboard.') : toProblem(query.error).message} />}
      {d && (
        <>
          <div className={styles.tiles}>
            <Tile label={t('dashboard.readiness', 'Readiness')} value={d.readiness_pct !== null ? `${d.readiness_pct}%` : '—'} />
            <Tile label={t('dashboard.weighted', 'Weighted score')} value={d.weighted_score ?? '—'} />
            <Tile label={t('dashboard.openFindings', 'Open findings')} value={d.open_findings} />
            <Tile label={t('dashboard.mismatches', 'Mismatches')} value={d.mismatch_count} />
            <Tile label={t('dashboard.devices', 'Devices encrypted')} value={`${d.devices.encrypted}/${d.devices.total}`}
              note={t('dashboard.stale', '{{n}} stale', { n: d.devices.stale })} />
          </div>
          {!d.assessment_id && <p className={ui.quietNotice}>{t('dashboard.noAssessment', 'Start and evaluate an assessment to see your scores.')}</p>}

          <section className={styles.section} aria-labelledby="chapters">
            <h2 id="chapters" className={ui.sectionTitle}>{t('dashboard.byChapter', 'Requirement status by chapter')}</h2>
            {chart.length > 0 && (
              <div className={styles.chart} role="img" aria-label={t('dashboard.chartLabel', 'Stacked bar chart of requirement status by chapter. The same numbers are in the findings list.')}>
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={chart} layout="vertical" margin={{ left: 40 }}>
                    <XAxis type="number" allowDecimals={false} stroke={chartTheme.axisText} fontSize={chartTheme.fontSize} />
                    <YAxis type="category" dataKey="area" width={110} stroke={chartTheme.axisText} fontSize={chartTheme.fontSize} />
                    <Tooltip />
                    <Legend formatter={statusLabel} />
                    {STATUSES.map((s) => <Bar key={s} dataKey={s} stackId="a" fill={chartTheme.status[s]} isAnimationActive={false} />)}
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
          </section>

          <section className={styles.section} aria-labelledby="top-risks">
            <h2 id="top-risks" className={ui.sectionTitle}>{t('dashboard.topRisks', 'Top 10 risks')}</h2>
            {d.top_risks.length === 0 ? <p className={ui.quietNotice}>{t('dashboard.noRisks', 'No open findings.')}</p> : (
              <div className={ui.tableCard}>
                <table className={ui.table}>
                  <thead><tr>
                    <th scope="col">{t('findings.rule', 'Rule')}</th>
                    <th scope="col">{t('findings.status', 'Status')}</th>
                    <th scope="col">{t('findings.risk', 'Risk')}</th>
                  </tr></thead>
                  <tbody>
                    {d.top_risks.map((r) => (
                      <tr key={r.requirement_id}>
                        <td><span className={ui.code}>{r.requirement_id}</span> <span className={ui.cellMeta}>{r.ref}</span>
                          <div className={ui.cellTitle}>{r.title}</div></td>
                        <td><ResultBadge status={r.status} /></td>
                        <td className={ui.numCell}>{t(`band.${r.risk_band}`, r.risk_band)} ({r.risk_score})</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className={styles.section} aria-labelledby="deadlines">
            <h2 id="deadlines" className={ui.sectionTitle}>{t('dashboard.deadlines', 'Open breaches and requests')}</h2>
            {d.open_breaches.length + d.open_requests.length === 0
              ? <p className={ui.quietNotice}>{t('dashboard.noDeadlines', 'Nothing open.')}</p>
              : (
                <ul className={styles.clockList}>
                  {d.open_breaches.map((b) => (
                    <li key={b.id}><span className={ui.cellTitle}>{b.reference}</span>
                      <ClockBar clock={b.clock} stopped={b.notified} label={t('breaches.clockFor', '72-hour clock for {{ref}}', { ref: b.reference })} /></li>
                  ))}
                  {d.open_requests.map((r) => (
                    <li key={r.id}><span className={ui.cellTitle}>{r.reference}</span>
                      <ClockBar clock={r.clock} label={t('requests.clockFor', 'Deadline for {{ref}}', { ref: r.reference })} /></li>
                  ))}
                </ul>
              )}
          </section>

          <section className={styles.section} aria-labelledby="integrations">
            <h2 id="integrations" className={ui.sectionTitle}>{t('dashboard.integrations', 'Integration health')}</h2>
            {d.integrations.length === 0 ? <p className={ui.quietNotice}>{t('dashboard.noIntegrations', 'No connectors set up.')}</p> : (
              <ul className={styles.clockList}>
                {d.integrations.map((i) => (
                  <li key={i.id}><span className={ui.cellTitle}>{i.type}</span> <span className={ui.tag}>{i.status}</span>
                    <div className={ui.cellMeta}>{i.last_sync_at ? new Date(i.last_sync_at).toLocaleString() : t('dashboard.neverRun', 'Never run')}{i.last_error ? ` · ${i.last_error}` : ''}</div></li>
                ))}
              </ul>
            )}
          </section>
        </>
      )}
    </div>
  );
};

const Tile: React.FC<{ label: string; value: React.ReactNode; note?: string }> = ({ label, value, note }) => (
  <div className={styles.tile}>
    <div className={styles.tileLabel}>{label}</div>
    <div className={styles.tileValue}>{value}</div>
    {note && <div className={styles.tileNote}>{note}</div>}
  </div>
);
