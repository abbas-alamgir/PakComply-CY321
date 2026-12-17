import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { privacyApi, type Breach } from '../api/privacyOps';
import { toProblem } from '../api/http';
import type { Role } from '../types';
import { PageHeader } from '../components/PageHeader';
import { ErrorState } from '../components/ErrorState';
import { TableSkeleton } from '../components/Skeleton';
import { ClockBar } from '../components/ClockBar';
import { FormError } from '../auth/forms';
import ui from '../styles/ui.module.css';
import styles from './EvidenceView.module.css';

const toIso = (local: string) => (local ? new Date(local).toISOString() : undefined);

export const BreachesView: React.FC<{ currentRole: Role }> = ({ currentRole }) => {
  const { t } = useTranslation();
  const lead = currentRole === 'admin' || currentRole === 'dpo';
  const breaches = useQuery({ queryKey: ['breaches'], queryFn: privacyApi.listBreaches });
  const [openId, setOpenId] = useState<string | null>(null);
  return (
    <div className={ui.page}>
      <PageHeader title={t('breaches.title', 'Breaches')}
        description={t('breaches.description', 'Record personal data breaches. The Commission must be told within 72 hours of becoming aware (s.13).')} />
      {lead && <NewBreach />}
      {breaches.isPending && <TableSkeleton rows={3} />}
      {breaches.isError && <ErrorState message={toProblem(breaches.error).status === 403
        ? t('breaches.noAccess', 'Your role cannot view breaches.') : toProblem(breaches.error).message} />}
      {breaches.data?.length === 0 && <p className={ui.quietNotice}>{t('breaches.none', 'No breaches recorded.')}</p>}
      {breaches.data && breaches.data.length > 0 && (
        <div className={ui.tableCard}>
          <table className={ui.table}>
            <thead><tr>
              <th scope="col">{t('breaches.reference', 'Reference')}</th>
              <th scope="col">{t('breaches.status', 'Status')}</th>
              <th scope="col">{t('breaches.clock', '72-hour clock')}</th>
              <th scope="col"><span className="sr-only">{t('breaches.actions', 'Actions')}</span></th>
            </tr></thead>
            <tbody>
              {breaches.data.map((b) => (
                <tr key={b.id}>
                  <td><div className={ui.cellTitle}>{b.reference}</div><div className={ui.cellMeta}>{b.description}</div></td>
                  <td><span className={ui.tag}>{t(`breachStatus.${b.status}`, b.status)}</span></td>
                  <td><ClockBar clock={b.clock} stopped={Boolean(b.commission_notified_at) || b.status === 'closed'}
                    label={t('breaches.clockFor', '72-hour clock for {{ref}}', { ref: b.reference })} /></td>
                  <td>
                    <button type="button" className={ui.secondaryButton} aria-expanded={openId === b.id}
                      onClick={() => setOpenId(openId === b.id ? null : b.id)}>
                      {openId === b.id ? t('breaches.hide', 'Hide') : t('breaches.open', 'Open {{ref}}', { ref: b.reference })}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {breaches.data?.filter((b) => b.id === openId).map((b) => <BreachDetail key={b.id} breach={b} lead={lead} />)}
    </div>
  );
};

const NewBreach: React.FC = () => {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [aware, setAware] = useState('');
  const [detected, setDetected] = useState('');
  const [description, setDescription] = useState('');
  const [error, setError] = useState('');
  const create = useMutation({
    mutationFn: privacyApi.createBreach,
    onSuccess: () => { setAware(''); setDetected(''); setDescription(''); setError(''); qc.invalidateQueries({ queryKey: ['breaches'] }); },
    onError: (e) => setError(toProblem(e).message),
  });
  return (
    <form className={styles.card} noValidate aria-labelledby="breach-form" onSubmit={(e) => {
      e.preventDefault();
      if (!aware || !detected || !description.trim()) { setError(t('breaches.required', 'Fill in when it was detected, when you became aware, and what happened.')); return; }
      create.mutate({ detected_at: toIso(detected), aware_at: toIso(aware), description });
    }}>
      <h2 id="breach-form" className={ui.sectionTitle}>{t('breaches.add', 'Record a breach')}</h2>
      <FormError message={error} />
      <div className={styles.formGrid}>
        <label className={ui.field}><span className={ui.fieldLabel}>{t('breaches.detected', 'Detected at')}</span>
          <input className={ui.input} type="datetime-local" value={detected} onChange={(e) => setDetected(e.target.value)} /></label>
        <label className={ui.field}><span className={ui.fieldLabel}>{t('breaches.aware', 'Became aware at (starts the clock)')}</span>
          <input className={ui.input} type="datetime-local" value={aware} onChange={(e) => setAware(e.target.value)} /></label>
      </div>
      <label className={ui.field}><span className={ui.fieldLabel}>{t('breaches.descriptionLabel', 'What happened')}</span>
        <textarea className={ui.textarea} rows={3} value={description} onChange={(e) => setDescription(e.target.value)} aria-describedby="breach-desc-hint" /></label>
      <p id="breach-desc-hint" className={ui.fieldHint}>
        {t('breaches.noPersonalData', 'Do not include personal data values such as names, CNIC numbers, emails or phone numbers.')}
      </p>
      <div className={styles.actions}>
        <button type="submit" className={ui.primaryButton} disabled={create.isPending}>{t('breaches.save', 'Save')}</button>
      </div>
    </form>
  );
};

const BreachDetail: React.FC<{ breach: Breach; lead: boolean }> = ({ breach, lead }) => {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const draft = useQuery({ queryKey: ['breach-draft', breach.id], queryFn: () => privacyApi.getDraft(breach.id) });
  const [consequences, setConsequences] = useState(breach.consequences);
  const [measures, setMeasures] = useState(breach.measures);
  const [delay, setDelay] = useState(breach.delay_reason);
  const [notified, setNotified] = useState('');
  const [error, setError] = useState('');
  const closed = breach.status === 'closed';
  const done = () => { setError(''); qc.invalidateQueries({ queryKey: ['breaches'] }); qc.invalidateQueries({ queryKey: ['breach-draft', breach.id] }); };
  const update = useMutation({
    mutationFn: (b: Parameters<typeof privacyApi.updateBreach>[1]) => privacyApi.updateBreach(breach.id, b),
    onSuccess: done, onError: (e) => setError(toProblem(e).message),
  });
  const approve = useMutation({ mutationFn: () => privacyApi.approveDraft(breach.id), onSuccess: done,
    onError: (e) => setError(toProblem(e).message) });
  return (
    <section className={styles.card} aria-labelledby={`breach-${breach.id}`}>
      <h2 id={`breach-${breach.id}`} className={ui.sectionTitle}>{breach.reference}</h2>
      <FormError message={error} />
      {lead && !closed && (
        <>
          <div className={styles.formGrid}>
            <label className={ui.field}><span className={ui.fieldLabel}>{t('breaches.consequences', 'Likely consequences')}</span>
              <textarea className={ui.textarea} rows={2} value={consequences} onChange={(e) => setConsequences(e.target.value)} /></label>
            <label className={ui.field}><span className={ui.fieldLabel}>{t('breaches.measures', 'Measures taken or proposed')}</span>
              <textarea className={ui.textarea} rows={2} value={measures} onChange={(e) => setMeasures(e.target.value)} /></label>
            <label className={ui.field}><span className={ui.fieldLabel}>{t('breaches.delayReason', 'Reason for any delay')}</span>
              <textarea className={ui.textarea} rows={2} value={delay} onChange={(e) => setDelay(e.target.value)} /></label>
            <label className={ui.field}><span className={ui.fieldLabel}>{t('breaches.notifiedAt', 'Commission notified at')}</span>
              <input className={ui.input} type="datetime-local" value={notified} onChange={(e) => setNotified(e.target.value)} /></label>
          </div>
          <div className={styles.actions}>
            <button type="button" className={ui.primaryButton} disabled={update.isPending}
              onClick={() => update.mutate({ consequences, measures, delay_reason: delay, ...(notified ? { commission_notified_at: toIso(notified) } : {}) })}>
              {t('breaches.save', 'Save')}
            </button>
            <button type="button" className={ui.secondaryButton} disabled={update.isPending}
              onClick={() => update.mutate({ status: 'closed', delay_reason: delay })}>
              {t('breaches.close', 'Close breach')}
            </button>
          </div>
        </>
      )}
      <h3 className={ui.sectionTitle}>{t('breaches.draft', 'Notification draft (s.13(3))')}</h3>
      {draft.data && (
        <>
          <pre className={ui.quietNotice} style={{ whiteSpace: 'pre-wrap' }}>{draft.data.text}</pre>
          {draft.data.approved_at ? (
            <p className={ui.successNotice} role="status">{t('breaches.approved', 'Approved on {{date}}', { date: new Date(draft.data.approved_at).toLocaleString() })}</p>
          ) : lead && (
            <button type="button" className={ui.primaryButton} onClick={() => approve.mutate()} disabled={approve.isPending}>
              {t('breaches.approve', 'Approve draft')}
            </button>
          )}
        </>
      )}
    </section>
  );
};
