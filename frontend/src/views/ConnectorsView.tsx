import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { integrationsApi, type ConnectorType, type IntegrationRecord } from '../api/integrations';
import { toProblem } from '../api/http';
import type { Role } from '../types';
import { PageHeader } from '../components/PageHeader';
import { ErrorState } from '../components/ErrorState';
import { TableSkeleton } from '../components/Skeleton';
import { FormError } from '../auth/forms';
import ui from '../styles/ui.module.css';
import styles from './EvidenceView.module.css';

const HINTS: Record<ConnectorType, string> = {
  google_workspace: '{"client_email": "...", "private_key": "-----BEGIN PRIVATE KEY-----..."}',
  microsoft365: '{"tenant_id": "...", "client_id": "...", "client_secret": "..."}',
  aws: '{"role_arn": "arn:aws:iam::123456789012:role/PakComplyAudit", "external_id": "..."}',
};

/**
 * Read-only connectors (BUILD_SPEC 8.7, 8.8): add, run now, disable. Admins and engineers manage;
 * DPOs and auditors read. The credential is write-only: the API never returns it.
 */
export const ConnectorsView: React.FC<{ currentRole: Role }> = ({ currentRole }) => {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const manager = currentRole === 'admin' || currentRole === 'engineer';
  const [type, setType] = useState<ConnectorType>('google_workspace');
  const [credential, setCredential] = useState('');
  const [adminEmail, setAdminEmail] = useState('');
  const [regions, setRegions] = useState('');
  const [schedule, setSchedule] = useState<'daily' | 'manual'>('daily');
  const [error, setError] = useState('');
  const list = useQuery({ queryKey: ['integrations'], queryFn: integrationsApi.list });
  const refresh = () => qc.invalidateQueries({ queryKey: ['integrations'] });
  const fail = (e: unknown) => setError(toProblem(e).message);
  const create = useMutation({
    mutationFn: integrationsApi.create,
    onSuccess: () => { setError(''); setCredential(''); refresh(); },
    onError: fail,
  });
  const run = useMutation({ mutationFn: integrationsApi.run, onSuccess: refresh, onError: fail });
  const disable = useMutation({ mutationFn: integrationsApi.disable, onSuccess: refresh, onError: fail });

  const onSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    let parsed: Record<string, string>;
    try {
      parsed = JSON.parse(credential);
    } catch {
      setError(t('connectors.badJson', 'Paste the credential as JSON.'));
      return;
    }
    const config: IntegrationRecord['config_json'] = {};
    if (type === 'google_workspace') config.admin_email = adminEmail.trim();
    if (type === 'aws' && regions.trim()) config.regions = regions.split(',').map((r) => r.trim()).filter(Boolean);
    create.mutate({ type, credential: parsed, config_json: config, schedule });
  };
  const onDisable = (i: IntegrationRecord) => {
    if (window.confirm(t('connectors.disableConfirm', 'Disable {{name}} and delete its stored credential?', { name: i.type_display }))) {
      disable.mutate(i.id);
    }
  };
  const health = (h: string) => t(`connectors.health.${h}`, h.replace(/_/g, ' '));
  const when = (d: string | null) => (d ? new Date(d).toLocaleString() : t('connectors.never', 'Never'));

  return (
    <div className={ui.page}>
      <PageHeader title={t('connectors.title', 'Connectors')}
        description={t('connectors.description', 'Read-only connections to Google Workspace, Microsoft 365 and AWS. They run every day; results feed the security checks (s.9).')} />
      {manager && (
        <form className={styles.card} noValidate aria-labelledby="add-connector" onSubmit={onSubmit}>
          <h2 id="add-connector" className={ui.sectionTitle}>{t('connectors.add', 'Add a connector')}</h2>
          <FormError message={error} />
          <label className={ui.field}><span className={ui.fieldLabel}>{t('connectors.type', 'Service')}</span>
            <select className={ui.input} value={type} onChange={(e) => setType(e.target.value as ConnectorType)}>
              <option value="google_workspace">Google Workspace</option>
              <option value="microsoft365">Microsoft 365</option>
              <option value="aws">Amazon Web Services</option>
            </select></label>
          <label className={ui.field}><span className={ui.fieldLabel}>{t('connectors.credential', 'Read-only credential (JSON)')}</span>
            <textarea className={ui.input} rows={4} value={credential} autoComplete="off" spellCheck={false}
              aria-describedby="credential-hint" placeholder={HINTS[type]} onChange={(e) => setCredential(e.target.value)} /></label>
          <p id="credential-hint" className={ui.fieldHint}>{t('connectors.credentialHint', 'Stored encrypted. It is never shown again.')}</p>
          {type === 'google_workspace' && (
            <label className={ui.field}><span className={ui.fieldLabel}>{t('connectors.adminEmail', 'Super admin email (delegation subject)')}</span>
              <input className={ui.input} type="email" value={adminEmail} onChange={(e) => setAdminEmail(e.target.value)} /></label>
          )}
          {type === 'aws' && (
            <label className={ui.field}><span className={ui.fieldLabel}>{t('connectors.regions', 'Regions (comma separated; empty = all enabled)')}</span>
              <input className={ui.input} value={regions} onChange={(e) => setRegions(e.target.value)} /></label>
          )}
          <label className={ui.field}><span className={ui.fieldLabel}>{t('connectors.schedule', 'Schedule')}</span>
            <select className={ui.input} value={schedule} onChange={(e) => setSchedule(e.target.value as 'daily' | 'manual')}>
              <option value="daily">{t('connectors.daily', 'Every day')}</option>
              <option value="manual">{t('connectors.manual', 'Only when I press Run now')}</option>
            </select></label>
          <div className={styles.actions}>
            <button type="submit" className={ui.primaryButton} disabled={create.isPending}>{t('connectors.save', 'Save connector')}</button>
          </div>
        </form>
      )}
      {list.isPending && <TableSkeleton rows={3} />}
      {list.isError && <ErrorState message={toProblem(list.error).status === 403
        ? t('connectors.noAccess', 'Your role cannot view connectors.') : toProblem(list.error).message} />}
      {list.data?.length === 0 && <p className={ui.quietNotice}>{t('connectors.none', 'No connectors yet.')}</p>}
      {list.data && list.data.length > 0 && (
        <div className={ui.tableCard}>
          <table className={ui.table}>
            <thead><tr>
              <th scope="col">{t('connectors.service', 'Service')}</th>
              <th scope="col">{t('connectors.healthCol', 'Health')}</th>
              <th scope="col">{t('connectors.lastSuccess', 'Last successful run')}</th>
              <th scope="col">{t('connectors.resources', 'Resources')}</th>
              {manager && <th scope="col">{t('connectors.actions', 'Actions')}</th>}
            </tr></thead>
            <tbody>
              {list.data.map((i) => (
                <tr key={i.id}>
                  <td><div className={ui.cellTitle}>{i.type_display}</div>
                    <div className={ui.cellMeta}>{t(`connectors.${i.schedule}`, i.schedule)}</div></td>
                  <td><span className={ui.tag}>{health(i.health)}</span>
                    {i.last_error && <div className={ui.cellMeta} role="note">{i.last_error}</div>}</td>
                  <td>{when(i.last_sync_at)}</td>
                  <td>{i.resources_count}</td>
                  {manager && <td>{i.status !== 'disabled' && (<>
                    <button type="button" className={ui.secondaryButton} disabled={run.isPending || !i.has_credential}
                      onClick={() => run.mutate(i.id)} aria-label={t('connectors.runFor', 'Run {{name}} now', { name: i.type_display })}>
                      {t('connectors.run', 'Run now')}</button>{' '}
                    <button type="button" className={ui.secondaryButton} disabled={disable.isPending} onClick={() => onDisable(i)}
                      aria-label={t('connectors.disableFor', 'Disable {{name}}', { name: i.type_display })}>
                      {t('connectors.disable', 'Disable')}</button></>)}</td>}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};
