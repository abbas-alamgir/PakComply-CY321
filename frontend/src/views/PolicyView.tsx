import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { inventoryApi, type ItemStatus, type PolicyAnalysis } from '../api/inventory';
import { toProblem } from '../api/http';
import type { Role } from '../types';
import { PageHeader } from '../components/PageHeader';
import { DisclaimerNotice } from '../components/DisclaimerNotice';
import { ErrorState } from '../components/ErrorState';
import { TableSkeleton } from '../components/Skeleton';
import { StatusBadge } from '../components/StatusBadge';
import { FormError } from '../auth/forms';
import ui from '../styles/ui.module.css';
import styles from './EvidenceView.module.css';

const ITEM_LABELS: Record<string, string> = {
  data_collected: '(a) Data collected',
  legal_basis_and_retention: '(b) Legal basis and retention',
  data_source: '(c) Source of the data',
  cross_border_transfers: '(d) Transfers abroad',
  rights_and_contact: '(e) Rights and contact',
  third_parties: '(f) Third parties',
  restriction_choices: '(g) Choices to restrict processing',
  obligatory_or_voluntary: '(h) Obligatory or voluntary',
  refusal_consequences: '(i) Consequences of refusing',
  withdrawal_of_consent: 'Withdrawing consent (s.6(4))',
  grievance_channel: 'Complaint channel (s.28)',
  children: 'Children (s.14)',
  sensitive_data: 'Sensitive data (s.15)',
  retention_period_stated: 'Retention period stated (s.10)',
};
const BADGE: Record<ItemStatus, 'met' | 'partial' | 'gap'> = { present: 'met', unclear: 'partial', missing: 'gap' };

type Source = 'paste' | 'url' | 'upload';

export const PolicyView: React.FC<{ currentRole: Role }> = ({ currentRole }) => {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const lead = currentRole === 'admin' || currentRole === 'dpo';
  const policies = useQuery({ queryKey: ['policies'], queryFn: inventoryApi.listPolicies });
  const [selected, setSelected] = useState<string | null>(null);
  const current = selected ?? policies.data?.[0]?.id ?? null;
  const analysis = useQuery({
    queryKey: ['policy-analysis', current],
    queryFn: () => inventoryApi.getAnalysis(current as string),
    enabled: Boolean(current),
    retry: false,
  });
  const [source, setSource] = useState<Source>('paste');
  const [text, setText] = useState('');
  const [url, setUrl] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState('');
  const add = useMutation({
    mutationFn: async () => {
      const doc = await inventoryApi.addPolicy({ source, text, url, file: file ?? undefined });
      await inventoryApi.analyze(doc.id);
      return doc;
    },
    onSuccess: (doc) => {
      setText(''); setUrl(''); setFile(null); setError(''); setSelected(doc.id);
      qc.invalidateQueries({ queryKey: ['policies'] });
      qc.invalidateQueries({ queryKey: ['policy-analysis', doc.id] });
      qc.invalidateQueries({ queryKey: ['vendors'] });
    },
    onError: (e) => setError(toProblem(e).message),
  });

  return (
    <div className={ui.page}>
      <PageHeader
        title={t('policy.title', 'Privacy notice')}
        description={t('policy.description', 'Check your privacy notice against the 9 items of s.7(1). Every version is kept as your notice register.')}
      />
      <DisclaimerNotice />
      {lead && (
        <form className={styles.card} noValidate aria-labelledby="policy-form"
          onSubmit={(e) => { e.preventDefault(); add.mutate(); }}>
          <h2 id="policy-form" className={ui.sectionTitle}>{t('policy.add', 'Add and analyse a notice')}</h2>
          <FormError message={error} />
          <label className={ui.field}><span className={ui.fieldLabel}>{t('policy.source', 'Source')}</span>
            <select className={ui.select} value={source} onChange={(e) => setSource(e.target.value as Source)}>
              <option value="paste">{t('policy.paste', 'Paste text')}</option>
              <option value="url">{t('policy.url', 'Web address')}</option>
              <option value="upload">{t('policy.upload', 'PDF or Word file')}</option>
            </select></label>
          {source === 'paste' && (
            <label className={ui.field}><span className={ui.fieldLabel}>{t('policy.text', 'Notice text')}</span>
              <textarea className={ui.textarea} rows={8} value={text} onChange={(e) => setText(e.target.value)} /></label>
          )}
          {source === 'url' && (
            <label className={ui.field}><span className={ui.fieldLabel}>{t('policy.url', 'Web address')}</span>
              <input className={ui.input} type="url" value={url} onChange={(e) => setUrl(e.target.value)} /></label>
          )}
          {source === 'upload' && (
            <label className={ui.field}><span className={ui.fieldLabel}>{t('policy.upload', 'PDF or Word file')}</span>
              <input type="file" accept=".pdf,.docx" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></label>
          )}
          <div className={styles.actions}>
            <button type="submit" className={ui.primaryButton} disabled={add.isPending}>
              {add.isPending ? t('policy.analysing', 'Analysing…') : t('policy.analyse', 'Analyse')}
            </button>
          </div>
        </form>
      )}
      {policies.isPending && <TableSkeleton rows={3} />}
      {policies.isError && <ErrorState message={toProblem(policies.error).message} />}
      {policies.data && policies.data.length === 0 && <p className={ui.quietNotice}>{t('policy.none', 'No notice added yet.')}</p>}
      {policies.data && policies.data.length > 0 && (
        <label className={ui.field}><span className={ui.fieldLabel}>{t('policy.version', 'Version')}</span>
          <select className={ui.select} value={current ?? ''} onChange={(e) => setSelected(e.target.value)}>
            {policies.data.map((p) => (
              <option key={p.id} value={p.id}>
                v{p.version} · {new Date(p.uploaded_at).toLocaleDateString()}{p.latest_score !== null ? ` · ${Math.round(p.latest_score * 9)}/9` : ''}
              </option>
            ))}
          </select></label>
      )}
      {analysis.data && <AnalysisResult analysis={analysis.data} />}
    </div>
  );
};

const AnalysisResult: React.FC<{ analysis: PolicyAnalysis }> = ({ analysis }) => {
  const { t } = useTranslation();
  const r = analysis.result_json;
  const present = r.notice_items.filter((k) => r.items[k]?.status === 'present').length;
  return (
    <section aria-labelledby="analysis-heading" className={styles.section}>
      <h2 id="analysis-heading" className={ui.sectionTitle}>
        {t('policy.score', 'Score: {{present}} of 9 items present', { present })}
      </h2>
      <p className={ui.cellMeta}>
        {analysis.analyzer === 'llm' ? t('policy.byAi', 'Analysed by AI ({{model}}); quotes are checked against the text.', { model: analysis.model_name })
          : t('policy.byKeywords', 'Analysed by keyword rules.')}
      </p>
      {r.note && <p className={ui.quietNotice} role="note">{r.note}</p>}
      {r.unnamed_vendors.length > 0 && (
        <p className={ui.errorNotice} role="alert">
          {t('policy.unnamedVendors', 'Vendors not named in the notice: {{names}}', { names: r.unnamed_vendors.join(', ') })}
        </p>
      )}
      {r.undisclosed_transfer_countries.length > 0 && (
        <p className={ui.errorNotice} role="alert">
          {t('policy.undisclosed', 'Transfers to countries the notice does not mention: {{c}}', { c: r.undisclosed_transfer_countries.join(', ') })}
        </p>
      )}
      <div className={ui.tableCard}>
        <table className={ui.table}>
          <thead><tr>
            <th scope="col">{t('policy.item', 'Item')}</th>
            <th scope="col">{t('findings.status', 'Status')}</th>
            <th scope="col">{t('policy.quotes', 'Where it is in the notice')}</th>
          </tr></thead>
          <tbody>
            {[...r.notice_items, ...r.extra_items].map((k) => {
              const item = r.items[k];
              if (!item) return null;
              return (
                <tr key={k}>
                  <td className={ui.cellTitle}>{t(`policyItem.${k}`, ITEM_LABELS[k] ?? k)}</td>
                  <td><StatusBadge status={BADGE[item.status]} label={t(`itemStatus.${item.status}`, item.status)} /></td>
                  <td>{item.quotes.length ? item.quotes.map((q) => <blockquote key={q.start}><mark>{q.text}</mark></blockquote>) : '—'}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
};
