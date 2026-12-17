import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { reportDownloadUrl, reportingApi } from '../api/reporting';
import { toProblem } from '../api/http';
import type { Role } from '../types';
import { DisclaimerNotice } from '../components/DisclaimerNotice';
import { TableSkeleton } from '../components/Skeleton';
import { ErrorState } from '../components/ErrorState';
import { PageHeader } from '../components/PageHeader';
import { FormError } from '../auth/forms';
import { chartTheme } from '../styles/chartTheme';
import ui from '../styles/ui.module.css';
import styles from './ReportsView.module.css';

interface ReportsViewProps {
  currentRole: Role;
}

export const ReportsView: React.FC<ReportsViewProps> = ({ currentRole }) => {
  const { t, i18n } = useTranslation();
  const qc = useQueryClient();
  const lead = currentRole === 'admin' || currentRole === 'dpo';
  const reports = useQuery({ queryKey: ['reports'], queryFn: reportingApi.listReports });
  const dashboard = useQuery({ queryKey: ['dashboard'], queryFn: reportingApi.getDashboard });
  const [language, setLanguage] = useState<'en' | 'ur'>(i18n.language === 'ur' ? 'ur' : 'en');
  const [error, setError] = useState('');
  const generate = useMutation({
    mutationFn: () => reportingApi.generateReport(dashboard.data?.assessment_id as string, language),
    onSuccess: () => { setError(''); qc.invalidateQueries({ queryKey: ['reports'] }); },
    onError: (e) => setError(toProblem(e).message),
  });
  const fmt = (d: string) => new Intl.DateTimeFormat(i18n.language, { dateStyle: 'medium' }).format(new Date(d));
  const trend = (dashboard.data?.trend ?? []).map((p) => ({ date: fmt(p.started_at), score: p.readiness_pct }));

  return (
    <div className={ui.page}>
      <PageHeader title={t('reports.title', 'Compliance reports')}
        description={t('reports.description', 'PDF reports of an assessment in English or Urdu, each stored with its SHA-256 fingerprint.')} />
      <DisclaimerNotice />
      {lead && (
        <section className={ui.toolbar} aria-label={t('reports.generate', 'Generate a report')}>
          <label className={ui.field}><span className={ui.fieldLabel}>{t('reports.language', 'Language')}</span>
            <select className={ui.select} value={language} onChange={(e) => setLanguage(e.target.value as 'en' | 'ur')}>
              <option value="en">English</option>
              <option value="ur">اردو</option>
            </select></label>
          <button type="button" className={ui.primaryButton} disabled={!dashboard.data?.assessment_id || generate.isPending}
            onClick={() => generate.mutate()}>
            {generate.isPending ? t('reports.generating', 'Generating…') : t('reports.generate', 'Generate a report')}
          </button>
          {dashboard.data && !dashboard.data.assessment_id && (
            <p className={ui.fieldHint}>{t('reports.needAssessment', 'Start an assessment first.')}</p>
          )}
        </section>
      )}
      <FormError message={error} />

      {trend.length > 0 && (
        <section className={styles.chartCard} aria-labelledby="trend-heading">
          <h2 id="trend-heading" className={ui.sectionTitle}>{t('reports.trend', 'Readiness across assessments')}</h2>
          <div className={styles.chartWrapper} role="img" aria-label={t('reports.trendLabel', 'Line chart of readiness percentage by assessment date')}>
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={trend} margin={{ top: 10, right: 36, left: -20, bottom: 0 }}>
                <XAxis dataKey="date" stroke={chartTheme.axisText} fontSize={chartTheme.fontSize} tickLine={false} />
                <YAxis domain={[0, 100]} stroke={chartTheme.axisText} fontSize={chartTheme.fontSize} tickLine={false} />
                <Tooltip />
                <Line type="monotone" dataKey="score" stroke={chartTheme.series} strokeWidth={2} isAnimationActive={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </section>
      )}

      {reports.isPending && <TableSkeleton rows={3} />}
      {reports.isError && <ErrorState message={toProblem(reports.error).status === 403
        ? t('reports.noAccess', 'Your role cannot view reports.') : toProblem(reports.error).message} />}
      {reports.data?.length === 0 && <p className={ui.quietNotice}>{t('reports.none', 'No reports yet.')}</p>}
      {reports.data && reports.data.length > 0 && (
        <div className={ui.tableCard}>
          <table className={ui.table} aria-label={t('reports.title', 'Compliance reports')}>
            <thead><tr>
              <th scope="col">{t('reports.created', 'Created')}</th>
              <th scope="col">{t('reports.language', 'Language')}</th>
              <th scope="col">{t('reports.fingerprint', 'SHA-256')}</th>
              <th scope="col"><span className="sr-only">{t('reports.download', 'Download')}</span></th>
            </tr></thead>
            <tbody>
              {reports.data.map((r) => (
                <tr key={r.id}>
                  <td>{fmt(r.created_at)}<div className={ui.cellMeta}>{t('reports.pages', '{{n}} pages', { n: r.page_count })}</div></td>
                  <td>{r.language === 'ur' ? 'اردو' : 'English'}</td>
                  <td><span className={ui.code}>{r.sha256 ? `${r.sha256.slice(0, 16)}…` : '—'}</span></td>
                  <td>{r.status === 'ready'
                    ? <a className={ui.secondaryButton} href={reportDownloadUrl(r.id)} download>{t('reports.download', 'Download')}</a>
                    : <span className={ui.tag}>{t(`reportStatus.${r.status}`, r.status)}</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};
