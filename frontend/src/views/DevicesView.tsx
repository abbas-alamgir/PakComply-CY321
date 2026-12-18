import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { DEVICE_TESTS, devicesApi, type DeviceRecord, type EnrollCode } from '../api/devices';
import { toProblem } from '../api/http';
import type { Role } from '../types';
import { PageHeader } from '../components/PageHeader';
import { ErrorState } from '../components/ErrorState';
import { TableSkeleton } from '../components/Skeleton';
import { FormError } from '../auth/forms';
import ui from '../styles/ui.module.css';
import styles from './EvidenceView.module.css';

/** Agent enrolment and the device list (BUILD_SPEC 10.5). Admins and engineers manage; auditors and DPOs read. */
export const DevicesView: React.FC<{ currentRole: Role }> = ({ currentRole }) => {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const manager = currentRole === 'admin' || currentRole === 'engineer';
  const [maxUses, setMaxUses] = useState(10);
  const [code, setCode] = useState<EnrollCode | null>(null);
  const [error, setError] = useState('');
  const devices = useQuery({ queryKey: ['devices'], queryFn: devicesApi.list });
  const create = useMutation({
    mutationFn: () => devicesApi.createCode(maxUses),
    onSuccess: (c) => { setError(''); setCode(c); },
    onError: (e) => setError(toProblem(e).message),
  });
  const retire = useMutation({
    mutationFn: devicesApi.retire,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['devices'] }),
    onError: (e) => setError(toProblem(e).message),
  });
  const testLabel = (code: string) => t(`deviceTest.${code}`, code);
  const statusLabel = (s: string) => t(`result.${s}`, s.replace(/_/g, ' '));
  const onRetire = (d: DeviceRecord) => {
    if (window.confirm(t('devices.retireConfirm', 'Retire {{name}}? Its agent token stops working.', { name: d.hostname }))) {
      retire.mutate(d.id);
    }
  };

  return (
    <div className={ui.page}>
      <PageHeader title={t('devices.title', 'Devices')}
        description={t('devices.description', 'Staff computers checked by the PakComply agent: disk encryption, firewall, antivirus, updates and screen lock (s.9(2)(b)).')} />
      {manager && (
        <form className={styles.card} noValidate aria-labelledby="enrol-form"
          onSubmit={(e) => { e.preventDefault(); create.mutate(); }}>
          <h2 id="enrol-form" className={ui.sectionTitle}>{t('devices.enrol', 'Enrol a computer')}</h2>
          <FormError message={error} />
          <label className={ui.field}><span className={ui.fieldLabel}>{t('devices.maxUses', 'Number of computers')}</span>
            <input className={ui.input} type="number" min={1} max={500} value={maxUses}
              onChange={(e) => setMaxUses(Number(e.target.value) || 1)} /></label>
          <div className={styles.actions}>
            <button type="submit" className={ui.primaryButton} disabled={create.isPending}>
              {t('devices.createCode', 'Create enrolment code')}</button>
          </div>
          {code && (
            <div role="status">
              <p className={ui.cellTitle}>{t('devices.code', 'Enrolment code')}: <code>{code.code}</code></p>
              <p className={ui.fieldHint}>{t('devices.codeHint',
                'Valid until {{when}} for {{n}} computers. It is shown only once. On each computer run: install_windows.ps1 -Server <address> -Code <code>',
                { when: new Date(code.expires_at).toLocaleString(), n: code.max_uses })}</p>
            </div>
          )}
        </form>
      )}
      {devices.isPending && <TableSkeleton rows={3} />}
      {devices.isError && <ErrorState message={toProblem(devices.error).status === 403
        ? t('devices.noAccess', 'Your role cannot view devices.') : toProblem(devices.error).message} />}
      {devices.data?.length === 0 && <p className={ui.quietNotice}>{t('devices.none', 'No computers are enrolled yet.')}</p>}
      {devices.data && devices.data.length > 0 && (
        <div className={ui.tableCard}>
          <table className={ui.table}>
            <thead><tr>
              <th scope="col">{t('devices.device', 'Computer')}</th>
              <th scope="col">{t('devices.lastSeen', 'Last report')}</th>
              {DEVICE_TESTS.map((c) => <th key={c} scope="col">{testLabel(c)}</th>)}
              {manager && <th scope="col">{t('devices.actions', 'Actions')}</th>}
            </tr></thead>
            <tbody>
              {devices.data.map((d) => (
                <tr key={d.id}>
                  <td><div className={ui.cellTitle}>{d.hostname}</div>
                    <div className={ui.cellMeta}>{d.os} {d.os_version}{d.owner_email ? ` · ${d.owner_email}` : ''}</div>
                    {d.retired_at && <span className={ui.tag}>{t('devices.retired', 'Retired')}</span>}</td>
                  <td>{d.last_seen ? new Date(d.last_seen).toLocaleString() : t('devices.never', 'Never')}</td>
                  {DEVICE_TESTS.map((c) => (
                    <td key={c}>{d.results[c] ? <span className={ui.tag}>{statusLabel(d.results[c])}</span> : '—'}</td>
                  ))}
                  {manager && <td>{!d.retired_at && (
                    <button type="button" className={ui.secondaryButton} disabled={retire.isPending} onClick={() => onRetire(d)}
                      aria-label={t('devices.retireFor', 'Retire {{name}}', { name: d.hostname })}>
                      {t('devices.retire', 'Retire')}</button>)}</td>}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};
