import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { WEB_TESTS, websiteApi, type WebsiteScan } from '../api/website';
import { toProblem } from '../api/http';
import type { Role } from '../types';
import { PageHeader } from '../components/PageHeader';
import { ErrorState } from '../components/ErrorState';
import { TableSkeleton } from '../components/Skeleton';
import { FormError } from '../auth/forms';
import ui from '../styles/ui.module.css';
import styles from './EvidenceView.module.css';

const ScanResult: React.FC<{ scan: WebsiteScan }> = ({ scan }) => {
  const { t } = useTranslation();
  return (
    <section className={styles.card} aria-label={t('website.scanOf', 'Scan of {{when}}', { when: new Date(scan.started_at).toLocaleString() })}>
      <h3 className={styles.cardTitle}>{new Date(scan.started_at).toLocaleString()}
        {' '}<span className={ui.tag}>{t(`scanStatus.${scan.status}`, scan.status)}</span>
        {scan.child_directed && <> <span className={ui.tag}>{t('website.childDirected', 'Child-directed')}</span></>}</h3>
      {(scan.result_json.pages ?? []).map((page) => (
        <div key={page.url}>
          <p className={ui.cellTitle}>{page.url}</p>
          {page.error && <p className={ui.cellMeta}>{page.error}</p>}
          {page.checks && (
            <ul style={{ listStyle: 'none', padding: 0 }}>
              {WEB_TESTS.filter((c) => page.checks?.[c]).map((c) => (
                <li key={c}>
                  <span className={ui.tag}>{t(`result.${page.checks![c].status}`, page.checks![c].status.replace(/_/g, ' '))}</span>
                  {' '}<strong>{t(`webTest.${c}`, c)}</strong>: {page.checks![c].message}
                </li>
              ))}
            </ul>
          )}
          {page.policy_analysis && <p className={ui.cellMeta}>{page.policy_analysis}</p>}
        </div>
      ))}
    </section>
  );
};

/** Website scanner (BUILD_SPEC 8.6): admins, DPOs and engineers scan; auditors read. */
export const WebsiteView: React.FC<{ currentRole: Role }> = ({ currentRole }) => {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const canScan = currentRole === 'admin' || currentRole === 'dpo' || currentRole === 'engineer';
  const [urls, setUrls] = useState('');
  const [child, setChild] = useState(false);
  const [error, setError] = useState('');
  const scans = useQuery({ queryKey: ['website-scans'], queryFn: websiteApi.list });
  const scan = useMutation({
    mutationFn: () => websiteApi.scan(urls.split(/\s+/).filter(Boolean), child),
    onSuccess: () => { setError(''); qc.invalidateQueries({ queryKey: ['website-scans'] }); },
    onError: (e) => setError(toProblem(e).message),
  });
  return (
    <div className={ui.page}>
      <PageHeader title={t('website.title', 'Website')}
        description={t('website.description', 'Checks HTTPS, the privacy policy link, the consent banner, trackers before consent, pre-ticked boxes and a contact link.')} />
      {canScan && (
        <form className={styles.card} noValidate aria-labelledby="scan-form"
          onSubmit={(e) => { e.preventDefault(); if (urls.trim()) scan.mutate(); else setError(t('website.urlRequired', 'Enter at least one web address.')); }}>
          <h2 id="scan-form" className={ui.sectionTitle}>{t('website.scan', 'Scan your website')}</h2>
          <FormError message={error} />
          <label className={ui.field}><span className={ui.fieldLabel}>{t('website.urls', 'Web addresses (one per line, up to 5)')}</span>
            <textarea className={ui.textarea} rows={3} value={urls} onChange={(e) => setUrls(e.target.value)} /></label>
          <label className={styles.checkbox}>
            <input type="checkbox" checked={child} onChange={(e) => setChild(e.target.checked)} />
            {' '}{t('website.childLabel', 'This site is aimed at children')}</label>
          <div className={styles.actions}>
            <button type="submit" className={ui.primaryButton} disabled={scan.isPending}>
              {scan.isPending ? t('website.scanning', 'Scanning…') : t('website.scanNow', 'Scan now')}</button>
          </div>
        </form>
      )}
      {scans.isPending && <TableSkeleton rows={3} />}
      {scans.isError && <ErrorState message={toProblem(scans.error).status === 403
        ? t('website.noAccess', 'Your role cannot view website scans.') : toProblem(scans.error).message} />}
      {scans.data?.length === 0 && <p className={ui.quietNotice}>{t('website.none', 'No scans yet.')}</p>}
      <div className={styles.section}>
        {scans.data?.map((s) => <ScanResult key={s.id} scan={s} />)}
      </div>
    </div>
  );
};
