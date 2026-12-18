import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { portalApi, type AuditorGrant, type TrustPageSettings } from '../api/portal';
import type { ChecklistControl } from '../api/compliance';
import { resultsApi } from '../api/compliance';
import { toProblem } from '../api/http';
import type { Role } from '../types';
import { PageHeader } from '../components/PageHeader';
import { ErrorState } from '../components/ErrorState';
import { FormError } from '../auth/forms';
import ui from '../styles/ui.module.css';
import styles from './EvidenceView.module.css';

const inDays = (days: number) => new Date(Date.now() + days * 86400000).toISOString().slice(0, 10);

/**
 * Phase 8 portals: time-limited auditor grants, the public trust page, and the organisation's data
 * (export, AI rewording, deletion). Admins manage; DPOs read grants and the trust page.
 */
export const PortalView: React.FC<{ currentRole: Role }> = ({ currentRole }) => {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const admin = currentRole === 'admin';
  const [error, setError] = useState('');
  const fail = (e: unknown) => setError(toProblem(e).message);

  // --- Auditor grants
  const grants = useQuery({ queryKey: ['auditor-grants'], queryFn: portalApi.grants });
  const auditors = useQuery({ queryKey: ['auditors'], queryFn: portalApi.auditors, enabled: admin });
  const [auditor, setAuditor] = useState('');
  const [until, setUntil] = useState(inDays(30));
  const refreshGrants = () => qc.invalidateQueries({ queryKey: ['auditor-grants'] });
  const createGrant = useMutation({ mutationFn: portalApi.createGrant, onSuccess: () => { setError(''); refreshGrants(); }, onError: fail });
  const revoke = useMutation({ mutationFn: portalApi.revokeGrant, onSuccess: refreshGrants, onError: fail });
  const onGrant = (e: React.FormEvent) => {
    e.preventDefault();
    if (!auditor) { setError(t('portal.pickAuditor', 'Choose an auditor.')); return; }
    createGrant.mutate({ user: auditor, scope: ['all'], expires_at: new Date(`${until}T23:59:59`).toISOString() });
  };

  // --- Trust page
  const trust = useQuery({ queryKey: ['trust-page'], queryFn: portalApi.trustPage });
  const checklist = useQuery({ queryKey: ['checklist'], queryFn: resultsApi.getChecklist, enabled: admin });
  const controls = checklist.data?.groups.flatMap((g) => g.controls) ?? [];

  // --- Organisation data
  const org = useQuery({ queryKey: ['org-settings'], queryFn: portalApi.org, enabled: admin });
  const deletion = useQuery({ queryKey: ['org-deletion'], queryFn: portalApi.deletion, enabled: admin });
  const [confirmName, setConfirmName] = useState('');
  const setAi = useMutation({ mutationFn: portalApi.setAiRewording, onSuccess: () => qc.invalidateQueries({ queryKey: ['org-settings'] }), onError: fail });
  const refreshDeletion = () => qc.invalidateQueries({ queryKey: ['org-deletion'] });
  const schedule = useMutation({ mutationFn: portalApi.scheduleDeletion, onSuccess: () => { setError(''); setConfirmName(''); refreshDeletion(); }, onError: fail });
  const cancel = useMutation({ mutationFn: portalApi.cancelDeletion, onSuccess: refreshDeletion, onError: fail });
  const exportData = useMutation({
    mutationFn: portalApi.exportData,
    onSuccess: (blob) => {
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'pakcomply-export.zip';
      a.click();
      URL.revokeObjectURL(url);
    },
    onError: fail,
  });

  const state = (g: AuditorGrant) => t(`portal.state.${g.state}`, g.state);
  const date = (d: string | null) => (d ? new Date(d).toLocaleDateString() : '');

  return (
    <div className={ui.page}>
      <PageHeader title={t('portal.title', 'Portals and data')}
        description={t('portal.description', 'Give auditors time-limited read access, publish a trust page, and export or delete your organisation\'s data.')} />
      <FormError message={error} />

      <section className={styles.card} aria-labelledby="grants-title">
        <h2 id="grants-title" className={ui.sectionTitle}>{t('portal.grants', 'Auditor access')}</h2>
        {grants.isError && <ErrorState message={toProblem(grants.error).status === 403
          ? t('portal.noAccess', 'Your role cannot view this.') : toProblem(grants.error).message} />}
        {grants.data?.length === 0 && <p className={ui.quietNotice}>{t('portal.noGrants', 'No auditor has access. An auditor without an active grant sees nothing.')}</p>}
        {grants.data && grants.data.length > 0 && (
          <table className={ui.table}>
            <thead><tr>
              <th scope="col">{t('portal.auditor', 'Auditor')}</th>
              <th scope="col">{t('portal.until', 'Access until')}</th>
              <th scope="col">{t('portal.stateCol', 'State')}</th>
              {admin && <th scope="col">{t('portal.actions', 'Actions')}</th>}
            </tr></thead>
            <tbody>{grants.data.map((g) => (
              <tr key={g.id}>
                <td>{g.user_email}</td>
                <td>{date(g.expires_at)}</td>
                <td><span className={ui.tag}>{state(g)}</span></td>
                {admin && <td>{(g.state === 'active' || g.state === 'scheduled') && (
                  <button type="button" className={ui.secondaryButton} disabled={revoke.isPending} onClick={() => revoke.mutate(g.id)}
                    aria-label={t('portal.revokeFor', 'Revoke access for {{email}}', { email: g.user_email })}>
                    {t('portal.revoke', 'Revoke')}</button>)}</td>}
              </tr>))}
            </tbody>
          </table>
        )}
        {admin && (
          <form noValidate onSubmit={onGrant} aria-label={t('portal.grantForm', 'Grant auditor access')}>
            <label className={ui.field}><span className={ui.fieldLabel}>{t('portal.auditor', 'Auditor')}</span>
              <select className={ui.input} value={auditor} onChange={(e) => setAuditor(e.target.value)}>
                <option value="">{t('portal.choose', 'Choose…')}</option>
                {auditors.data?.map((u) => <option key={u.id} value={u.id}>{u.name ? `${u.name} (${u.email})` : u.email}</option>)}
              </select></label>
            <label className={ui.field}><span className={ui.fieldLabel}>{t('portal.until', 'Access until')}</span>
              <input className={ui.input} type="date" value={until} min={inDays(1)} max={inDays(365)}
                onChange={(e) => setUntil(e.target.value)} /></label>
            <div className={styles.actions}>
              <button type="submit" className={ui.primaryButton} disabled={createGrant.isPending}>{t('portal.grant', 'Grant access')}</button>
            </div>
          </form>
        )}
      </section>

      <section className={styles.card} aria-labelledby="trust-title">
        <h2 id="trust-title" className={ui.sectionTitle}>{t('portal.trust', 'Public trust page')}</h2>
        {trust.data?.public_url && (
          <p>{t('portal.liveAt', 'Live at')} <a href={trust.data.public_url}>{window.location.origin}{trust.data.public_url}</a></p>
        )}
        {admin ? (trust.data && (
          <TrustForm key={trust.data.updated_at ?? 'new'} initial={trust.data} controls={controls} onError={fail}
            onSaved={() => setError('')} />
        )) : trust.data && (
          <p>{trust.data.enabled ? t('portal.published', '{{n}} controls published.', { n: trust.data.published_controls.length })
            : t('portal.notPublished', 'The trust page is not published.')}</p>
        )}
      </section>

      {admin && (
        <section className={styles.card} aria-labelledby="data-title">
          <h2 id="data-title" className={ui.sectionTitle}>{t('portal.data', 'Your organisation\'s data')}</h2>
          <label className={ui.field}>
            <input type="checkbox" checked={Boolean(org.data?.ai_rewording)} disabled={!org.data?.ai_available || setAi.isPending}
              aria-describedby="ai-hint" onChange={(e) => setAi.mutate(e.target.checked)} />{' '}
            {t('portal.ai', 'Tailor recommendation wording with AI')}</label>
          <p id="ai-hint" className={ui.fieldHint}>{org.data?.ai_available
            ? t('portal.aiHint', 'The legal reference and fine amounts are checked after every rewrite; if they changed, the original text is kept.')
            : t('portal.aiOff', 'AI is not configured on this server.')}</p>
          <div className={styles.actions}>
            <button type="button" className={ui.secondaryButton} disabled={exportData.isPending} onClick={() => exportData.mutate()}>
              {t('portal.export', 'Download all data (JSON and CSV)')}</button>
          </div>
          <h3>{t('portal.delete', 'Delete the organisation')}</h3>
          {deletion.data?.scheduled ? (
            <>
              <p role="status">{t('portal.deleteScheduled', 'All data will be deleted on {{date}}. Evidence under legal retention is kept until its retention date.', { date: date(deletion.data.scheduled_for) })}</p>
              <button type="button" className={ui.secondaryButton} disabled={cancel.isPending} onClick={() => cancel.mutate()}>
                {t('portal.cancelDelete', 'Cancel the deletion')}</button>
            </>
          ) : (
            <form noValidate onSubmit={(e) => { e.preventDefault(); schedule.mutate(confirmName); }}>
              <label className={ui.field}><span className={ui.fieldLabel}>{t('portal.confirmName', 'Type the organisation name to confirm')}</span>
                <input className={ui.input} value={confirmName} autoComplete="off" onChange={(e) => setConfirmName(e.target.value)} /></label>
              <div className={styles.actions}>
                <button type="submit" className={ui.primaryButton} disabled={schedule.isPending || !confirmName}>
                  {t('portal.scheduleDelete', 'Delete in 30 days')}</button>
              </div>
            </form>
          )}
        </section>
      )}
    </div>
  );
};

/** The trust page form. Keyed on the saved version, so it starts from the server's values. */
const TrustForm: React.FC<{
  initial: TrustPageSettings; controls: ChecklistControl[]; onError: (e: unknown) => void; onSaved: () => void;
}> = ({ initial, controls, onError, onSaved }) => {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [form, setForm] = useState({
    enabled: initial.enabled, slug: initial.slug, headline: initial.headline, contact_email: initial.contact_email,
    published_controls: initial.published_controls,
  });
  const save = useMutation({
    mutationFn: portalApi.saveTrustPage,
    onSuccess: (data) => { onSaved(); qc.setQueryData(['trust-page'], data); },
    onError,
  });
  const toggle = (code: string) => setForm((f) => ({
    ...f, published_controls: f.published_controls.includes(code)
      ? f.published_controls.filter((c) => c !== code) : [...f.published_controls, code],
  }));
  return (
    <form noValidate onSubmit={(e) => { e.preventDefault(); save.mutate(form); }}>
      <label className={ui.field}>
        <input type="checkbox" checked={form.enabled} onChange={(e) => setForm({ ...form, enabled: e.target.checked })} />{' '}
        {t('portal.enabled', 'Publish the trust page')}</label>
      <label className={ui.field}><span className={ui.fieldLabel}>{t('portal.slug', 'Address (lowercase letters, numbers, hyphens)')}</span>
        <input className={ui.input} value={form.slug} onChange={(e) => setForm({ ...form, slug: e.target.value })} /></label>
      <label className={ui.field}><span className={ui.fieldLabel}>{t('portal.headline', 'Headline')}</span>
        <input className={ui.input} value={form.headline} maxLength={200} onChange={(e) => setForm({ ...form, headline: e.target.value })} /></label>
      <label className={ui.field}><span className={ui.fieldLabel}>{t('portal.contact', 'Privacy contact email')}</span>
        <input className={ui.input} type="email" value={form.contact_email} onChange={(e) => setForm({ ...form, contact_email: e.target.value })} /></label>
      <fieldset>
        <legend className={ui.fieldLabel}>{t('portal.publish', 'Controls to publish (evidence files are never shown)')}</legend>
        {controls.map((c) => (
          <label key={c.code} className={ui.field}>
            <input type="checkbox" checked={form.published_controls.includes(c.code)} onChange={() => toggle(c.code)} />{' '}
            {c.code} — {c.name}</label>
        ))}
      </fieldset>
      <div className={styles.actions}>
        <button type="submit" className={ui.primaryButton} disabled={save.isPending}>{t('portal.saveTrust', 'Save trust page')}</button>
      </div>
    </form>
  );
};
