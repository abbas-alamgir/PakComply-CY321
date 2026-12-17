import React from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { ALERT_TYPES, reportingApi } from '../api/reporting';
import { toProblem } from '../api/http';
import type { Role } from '../types';
import { PageHeader } from '../components/PageHeader';
import { ErrorState } from '../components/ErrorState';
import { TableSkeleton } from '../components/Skeleton';
import ui from '../styles/ui.module.css';
import styles from './EvidenceView.module.css';

export const AlertsView: React.FC<{ currentRole: Role }> = ({ currentRole }) => {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const canWrite = currentRole !== 'auditor';
  const alerts = useQuery({ queryKey: ['alerts'], queryFn: reportingApi.listAlerts });
  const prefs = useQuery({ queryKey: ['alert-prefs'], queryFn: reportingApi.getPreferences });
  const read = useMutation({ mutationFn: reportingApi.markRead, onSuccess: () => qc.invalidateQueries({ queryKey: ['alerts'] }) });
  const save = useMutation({ mutationFn: reportingApi.setPreferences,
    onSuccess: (p) => qc.setQueryData(['alert-prefs'], p) });
  const typeLabel = (k: string) => t(`alertType.${k}`, k.replace(/_/g, ' '));
  const toggle = (k: string, on: boolean) => {
    const cur = new Set(prefs.data?.email_types ?? []);
    if (on) cur.add(k); else cur.delete(k);
    save.mutate([...cur]);
  };
  return (
    <div className={ui.page}>
      <PageHeader title={t('alerts.title', 'Alerts')}
        description={t('alerts.description', 'Deadline clocks, failing checks, mismatches, stale devices, connector errors and expiring evidence.')} />
      {alerts.isPending && <TableSkeleton rows={4} />}
      {alerts.isError && <ErrorState message={toProblem(alerts.error).message} />}
      {alerts.data?.length === 0 && <p className={ui.quietNotice}>{t('alerts.none', 'No alerts.')}</p>}
      {alerts.data && alerts.data.length > 0 && (
        <ul className={styles.section} style={{ listStyle: 'none', padding: 0 }}>
          {alerts.data.map((a) => (
            <li key={a.id} className={styles.card}>
              <span className={ui.tag}>{typeLabel(a.type)}</span> <span className={ui.tag}>{t(`severity.${a.severity}`, a.severity)}</span>
              <div className={ui.cellTitle} style={{ fontWeight: a.read ? 400 : 600 }}>{a.title}</div>
              {a.message && <div className={ui.cellMeta}>{a.message}</div>}
              <div className={ui.cellMeta}>{new Date(a.created_at).toLocaleString()}</div>
              {!a.read && canWrite && (
                <button type="button" className={ui.secondaryButton} onClick={() => read.mutate(a.id)}
                  aria-label={t('alerts.markReadFor', 'Mark read: {{title}}', { title: a.title })}>
                  {t('alerts.markRead', 'Mark read')}
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      {prefs.data && (
        <fieldset className={ui.fieldset} disabled={!canWrite || save.isPending}>
          <legend className={ui.legend}>{t('alerts.emailPrefs', 'Email me about')}</legend>
          <p className={ui.fieldHint}>{t('alerts.emailHint', 'Emails are sent only when the server has email set up.')}</p>
          {ALERT_TYPES.map((k) => (
            <label key={k} className={styles.checkbox}>
              <input type="checkbox" checked={prefs.data.email_types.includes(k)} onChange={(e) => toggle(k, e.target.checked)} /> {typeLabel(k)}
            </label>
          ))}
        </fieldset>
      )}
    </div>
  );
};
