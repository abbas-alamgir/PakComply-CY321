import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import {
  ResponsiveContainer,
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
} from 'recharts';
import { apiClient } from '../api/client';
import { Role, Report } from '../types';
import { DisclaimerNotice } from '../components/DisclaimerNotice';
import { TableSkeleton } from '../components/Skeleton';
import { EmptyState } from '../components/EmptyState';
import { ErrorState } from '../components/ErrorState';
import { StatusBadge } from '../components/StatusBadge';
import { PageHeader } from '../components/PageHeader';
import { chartTheme } from '../styles/chartTheme';
import ui from '../styles/ui.module.css';
import styles from './ReportsView.module.css';

interface ReportsViewProps {
  currentRole: Role;
}

export const ReportsView: React.FC<ReportsViewProps> = ({ currentRole }) => {
  const { t, i18n } = useTranslation();
  const [successToast, setSuccessToast] = useState<string | null>(null);

  const isAuditor = currentRole === 'auditor';

  const {
    data: reports = [],
    isLoading,
    isError,
    refetch,
  } = useQuery({
    queryKey: ['reports'],
    queryFn: apiClient.getReports,
  });

  // Trend data for Recharts (trend chart only)
  const trendData = [
    { date: 'Jul 2026', score: 35 },
    { date: 'Aug 2026', score: 48 },
    { date: 'Sep 2026', score: 55 },
    { date: 'Oct 2026', score: 62.5 },
  ];

  const formatDate = (dateStr: string) => {
    try {
      return new Intl.DateTimeFormat(i18n.language, {
        year: 'numeric',
        month: 'short',
        day: 'numeric',
      }).format(new Date(dateStr));
    } catch {
      return dateStr;
    }
  };

  const handleGenerateReport = () => {
    // Simulate generation
    setSuccessToast(t('common.generated', 'Report generated'));
    setTimeout(() => setSuccessToast(null), 3000);
  };

  return (
    <div className={ui.page}>
      <PageHeader
        title={t('reports.title', 'Compliance reports')}
        description={t('reports.description', 'Generate auditable compliance evaluation summaries.')}
        actions={
          !isAuditor && (
            <button type="button" className={ui.primaryButton} onClick={handleGenerateReport}>
              {t('reports.generateButton', 'Generate report')}
            </button>
          )
        }
      />

      {/* Mandatory Statutory Disclaimer */}
      <DisclaimerNotice />

      {successToast && <div className={ui.successNotice} role="status">{successToast}</div>}

      {/* Compliance Score Trend Chart (Trend charts only) */}
      <section className={styles.chartCard}>
        <h2 className={ui.sectionTitle}>Compliance Score Progression Trend (%)</h2>
        <div className={styles.chartWrapper}>
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={trendData} margin={{ top: 10, right: 36, left: -20, bottom: 0 }}>
              <XAxis
                dataKey="date"
                stroke={chartTheme.axisText}
                fontSize={chartTheme.fontSize}
                tickLine={false}
                axisLine={{ stroke: chartTheme.axisLine }}
              />
              <YAxis
                domain={[0, 100]}
                stroke={chartTheme.axisText}
                fontSize={chartTheme.fontSize}
                tickLine={false}
                axisLine={{ stroke: chartTheme.axisLine }}
              />
              <Tooltip
                contentStyle={{
                  backgroundColor: chartTheme.tooltipBg,
                  borderColor: chartTheme.tooltipBorder,
                  borderRadius: chartTheme.tooltipRadius,
                  fontSize: chartTheme.fontSize,
                }}
              />
              <Line
                type="monotone"
                dataKey="score"
                stroke={chartTheme.series}
                strokeWidth={2}
                dot={{ r: 4, fill: chartTheme.series }}
                activeDot={{ r: 6 }}
                isAnimationActive={false}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </section>

      {isLoading && <TableSkeleton rows={3} />}
      {isError && (
        <ErrorState
          message="Unable to retrieve reports. Verify connection and retry."
          onRetry={() => refetch()}
        />
      )}

      {!isLoading && !isError && reports.length === 0 && (
        <EmptyState
          title={t('reports.emptyTitle', 'No reports generated')}
          description={t(
            'reports.emptyDesc',
            'Generate an assessment report for internal review or regulatory readiness audit.'
          )}
          actionLabel={!isAuditor ? t('reports.generateButton', 'Generate report') : undefined}
          onAction={handleGenerateReport}
        />
      )}

      {!isLoading && !isError && reports.length > 0 && (
        <div className={ui.tableCard}>
          <table className={ui.table} aria-label={t('reports.title', 'Compliance reports')}>
            <thead>
              <tr>
                <th scope="col">Title</th>
                <th scope="col" style={{ textAlign: 'end' }}>{t('reports.scoreLabel', 'Score')}</th>
                <th scope="col">Statutory Breakdown</th>
                <th scope="col">Generated by</th>
                <th scope="col" style={{ textAlign: 'end' }}>Date</th>
              </tr>
            </thead>
            <tbody>
              {reports.map((report: Report) => (
                <tr key={report.id}>
                  <td className={ui.cellTitle}>{report.title}</td>
                  <td style={{ textAlign: 'end' }} className={styles.scoreCell}>
                    {report.scorePercentage}%
                  </td>
                  <td>
                    <div className={styles.statusSummary}>
                      <span>
                        <StatusBadge status="met" showWord={false} /> {report.metCount}
                      </span>
                      <span>
                        <StatusBadge status="partial" showWord={false} /> {report.partialCount}
                      </span>
                      <span>
                        <StatusBadge status="gap" showWord={false} /> {report.gapCount}
                      </span>
                    </div>
                  </td>
                  <td>{report.generatedBy}</td>
                  <td style={{ textAlign: 'end' }} className={ui.numCell}>
                    {formatDate(report.generatedAt)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};
