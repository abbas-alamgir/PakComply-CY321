import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import {
  CSV_TEMPLATE_URL, LEGAL_BASES, ROPA_EXPORT_URL, inventoryApi,
  type ActivityInput, type ImportError, type LegalBasis, type Transfer, type Vendor,
} from '../api/inventory';
import { toProblem } from '../api/http';
import type { Role } from '../types';
import { PageHeader } from '../components/PageHeader';
import { ErrorState } from '../components/ErrorState';
import { TableSkeleton } from '../components/Skeleton';
import { FormError } from '../auth/forms';
import ui from '../styles/ui.module.css';
import styles from './EvidenceView.module.css';

type Tab = 'activities' | 'vendors' | 'transfers';
const isLead = (role: Role) => role === 'admin' || role === 'dpo';

export const InventoryView: React.FC<{ currentRole: Role }> = ({ currentRole }) => {
  const { t } = useTranslation();
  const [tab, setTab] = useState<Tab>('activities');
  const tabs: { id: Tab; label: string }[] = [
    { id: 'activities', label: t('inventory.activities', 'Processing activities') },
    { id: 'vendors', label: t('inventory.vendors', 'Vendors') },
    { id: 'transfers', label: t('inventory.transfers', 'Transfers abroad') },
  ];
  const lead = isLead(currentRole);
  return (
    <div className={ui.page}>
      <PageHeader
        title={t('inventory.title', 'Data inventory')}
        description={t('inventory.description', 'Your record of processing activities (ROPA), vendors and transfers abroad. Changes re-run the data checks.')}
      />
      <div className={ui.tabList} role="tablist">
        {tabs.map((x) => (
          <button key={x.id} type="button" role="tab" aria-selected={tab === x.id}
            className={`${ui.tabButton} ${tab === x.id ? ui.activeTab : ''}`.trim()} onClick={() => setTab(x.id)}>
            {x.label}
          </button>
        ))}
      </div>
      <div role="tabpanel">
        {tab === 'activities' && <Activities lead={lead} />}
        {tab === 'vendors' && <Vendors lead={lead} />}
        {tab === 'transfers' && <Transfers lead={lead} />}
      </div>
    </div>
  );
};

const yesNo = (v: boolean | null | undefined, t: (k: string, f: string) => string) =>
  v === true ? t('common.yes', 'Yes') : v === false ? t('common.no', 'No') : '—';

const Activities: React.FC<{ lead: boolean }> = ({ lead }) => {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const activities = useQuery({ queryKey: ['activities'], queryFn: inventoryApi.listActivities });
  const categories = useQuery({ queryKey: ['data-categories'], queryFn: inventoryApi.listCategories, enabled: lead });
  const empty: ActivityInput = { name: '', purpose: '', legal_basis: '', categories: [], explicit_consent_obtained: false,
    children_data: false, automated_decisions: false, cross_border: false, retention_mechanism: '', sensitive_condition: '' };
  const [draft, setDraft] = useState<ActivityInput>(empty);
  const [error, setError] = useState('');
  const [importErrors, setImportErrors] = useState<ImportError[]>([]);
  const [imported, setImported] = useState<number | null>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: ['activities'] });
  const create = useMutation({
    mutationFn: inventoryApi.createActivity,
    onSuccess: () => { setDraft(empty); setError(''); refresh(); },
    onError: (e) => setError(toProblem(e).message),
  });
  const importCsv = useMutation({
    mutationFn: inventoryApi.importCsv,
    onSuccess: (r) => { setImported(r.imported); setImportErrors([]); refresh(); },
    onError: (e: unknown) => {
      const rows = (e as { response?: { data?: { rows?: ImportError[] } } }).response?.data?.rows;
      setImported(null);
      setImportErrors(rows ?? [{ row: 0, errors: { file: [toProblem(e).message] } }]);
    },
  });
  const set = <K extends keyof ActivityInput>(k: K, v: ActivityInput[K]) => setDraft((d) => ({ ...d, [k]: v }));
  const check = (k: keyof ActivityInput, label: string) => (
    <label className={styles.checkbox}>
      <input type="checkbox" checked={Boolean(draft[k])} onChange={(e) => set(k, e.target.checked as never)} /> {label}
    </label>
  );

  return (
    <>
      <div className={ui.toolbar}>
        <a className={ui.secondaryButton} href={ROPA_EXPORT_URL} download>{t('inventory.export', 'Export ROPA (CSV)')}</a>
        {lead && <a className={ui.secondaryButton} href={CSV_TEMPLATE_URL} download>{t('inventory.template', 'CSV template')}</a>}
        {lead && (
          <label className={ui.secondaryButton}>
            {t('inventory.import', 'Import CSV')}
            <input type="file" accept=".csv,text/csv" className={styles.fileInput}
              onChange={(e) => { const f = e.target.files?.[0]; if (f) importCsv.mutate(f); e.target.value = ''; }} />
          </label>
        )}
      </div>
      {imported !== null && <p className={ui.successNotice} role="status">{t('inventory.imported', '{{count}} activities imported.', { count: imported })}</p>}
      {importErrors.length > 0 && (
        <div className={ui.errorNotice} role="alert">
          <p>{t('inventory.importFailed', 'Nothing was imported. Fix these rows:')}</p>
          <ul>
            {importErrors.map((r) => (
              <li key={r.row}>
                {t('inventory.row', 'Row {{row}}', { row: r.row })}: {Object.entries(r.errors).map(([f, m]) => `${f}: ${m.join(' ')}`).join('; ')}
              </li>
            ))}
          </ul>
        </div>
      )}
      {lead && (
        <form className={styles.card} noValidate aria-labelledby="activity-form"
          onSubmit={(e) => { e.preventDefault(); if (!draft.name?.trim()) { setError(t('inventory.nameRequired', 'Enter a name.')); return; } create.mutate(draft); }}>
          <h2 id="activity-form" className={ui.sectionTitle}>{t('inventory.addActivity', 'Add a processing activity')}</h2>
          <FormError message={error} />
          <div className={styles.formGrid}>
            <label className={ui.field}><span className={ui.fieldLabel}>{t('inventory.name', 'Name')}</span>
              <input className={ui.input} value={draft.name} maxLength={255} onChange={(e) => set('name', e.target.value)} /></label>
            <label className={ui.field}><span className={ui.fieldLabel}>{t('inventory.purpose', 'Purpose')}</span>
              <input className={ui.input} value={draft.purpose} onChange={(e) => set('purpose', e.target.value)} /></label>
            <label className={ui.field}><span className={ui.fieldLabel}>{t('inventory.legalBasis', 'Legal basis')}</span>
              <select className={ui.select} value={draft.legal_basis} onChange={(e) => set('legal_basis', e.target.value as LegalBasis)}>
                <option value="">—</option>
                {LEGAL_BASES.map((b) => <option key={b} value={b}>{t(`legalBasis.${b}`, b.replace(/_/g, ' '))}</option>)}
              </select></label>
            <label className={ui.field}><span className={ui.fieldLabel}>{t('inventory.categories', 'Data categories')}</span>
              <select multiple className={ui.select} value={draft.categories}
                onChange={(e) => set('categories', Array.from(e.target.selectedOptions, (o) => o.value))}>
                {categories.data?.map((c) => <option key={c.id} value={c.id}>{c.name} ({c.data_class})</option>)}
              </select></label>
            <label className={ui.field}><span className={ui.fieldLabel}>{t('inventory.retentionDays', 'Retention (days)')}</span>
              <input className={ui.input} type="number" min={0} value={draft.retention_period_days ?? ''}
                onChange={(e) => set('retention_period_days', e.target.value === '' ? null : Number(e.target.value))} /></label>
            <label className={ui.field}><span className={ui.fieldLabel}>{t('inventory.retentionMechanism', 'How data is deleted')}</span>
              <input className={ui.input} value={draft.retention_mechanism} onChange={(e) => set('retention_mechanism', e.target.value)} /></label>
            <label className={ui.field}><span className={ui.fieldLabel}>{t('inventory.sensitiveCondition', 's.15 condition (sensitive data)')}</span>
              <input className={ui.input} value={draft.sensitive_condition} onChange={(e) => set('sensitive_condition', e.target.value)} /></label>
          </div>
          {check('explicit_consent_obtained', t('inventory.explicitConsent', 'Explicit consent obtained'))}
          {check('children_data', t('inventory.children', 'Involves children'))}
          {check('automated_decisions', t('inventory.automated', 'Solely automated decisions'))}
          {check('cross_border', t('inventory.crossBorder', 'Data goes abroad'))}
          <div className={styles.actions}>
            <button type="submit" className={ui.primaryButton} disabled={create.isPending}>{t('inventory.save', 'Save')}</button>
          </div>
        </form>
      )}
      {activities.isPending && <TableSkeleton rows={4} />}
      {activities.isError && <ErrorState message={toProblem(activities.error).message} />}
      {activities.data && (
        activities.data.length === 0 ? <p className={ui.quietNotice}>{t('inventory.noActivities', 'No processing activities yet.')}</p> : (
          <div className={ui.tableCard}>
            <table className={ui.table}>
              <thead><tr>
                <th scope="col">{t('inventory.name', 'Name')}</th>
                <th scope="col">{t('inventory.legalBasis', 'Legal basis')}</th>
                <th scope="col">{t('inventory.dataClass', 'Highest data class')}</th>
                <th scope="col">{t('inventory.explicitConsent', 'Explicit consent obtained')}</th>
                <th scope="col">{t('inventory.retentionDays', 'Retention (days)')}</th>
              </tr></thead>
              <tbody>
                {activities.data.map((a) => (
                  <tr key={a.id}>
                    <td><div className={ui.cellTitle}>{a.name}</div><div className={ui.cellMeta}>{a.purpose}</div></td>
                    <td>{a.legal_basis ? t(`legalBasis.${a.legal_basis}`, a.legal_basis.replace(/_/g, ' ')) : '—'}</td>
                    <td><span className={ui.tag}>{t(`dataClass.${a.highest_data_class}`, a.highest_data_class)}</span></td>
                    <td>{yesNo(a.explicit_consent_obtained, t)}</td>
                    <td className={ui.numCell}>{a.retention_period_days ?? '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )
      )}
    </>
  );
};

const Vendors: React.FC<{ lead: boolean }> = ({ lead }) => {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const vendors = useQuery({ queryKey: ['vendors'], queryFn: inventoryApi.listVendors });
  const [name, setName] = useState('');
  const [role, setRole] = useState<Vendor['role']>('processor');
  const [country, setCountry] = useState('');
  const [error, setError] = useState('');
  const refresh = () => qc.invalidateQueries({ queryKey: ['vendors'] });
  const create = useMutation({
    mutationFn: inventoryApi.createVendor,
    onSuccess: () => { setName(''); setCountry(''); setError(''); refresh(); },
    onError: (e) => setError(toProblem(e).message),
  });
  const update = useMutation({
    mutationFn: ({ id, listed }: { id: string; listed: boolean }) => inventoryApi.updateVendor(id, { listed_in_notice: listed }),
    onSuccess: refresh,
  });
  return (
    <>
      {lead && (
        <form className={styles.card} noValidate aria-labelledby="vendor-form"
          onSubmit={(e) => { e.preventDefault(); if (!name.trim()) { setError(t('inventory.nameRequired', 'Enter a name.')); return; } create.mutate({ name, role, country }); }}>
          <h2 id="vendor-form" className={ui.sectionTitle}>{t('inventory.addVendor', 'Add a vendor')}</h2>
          <FormError message={error} />
          <div className={styles.formGrid}>
            <label className={ui.field}><span className={ui.fieldLabel}>{t('inventory.vendorName', 'Vendor name')}</span>
              <input className={ui.input} value={name} maxLength={255} onChange={(e) => setName(e.target.value)} /></label>
            <label className={ui.field}><span className={ui.fieldLabel}>{t('inventory.role', 'Role')}</span>
              <select className={ui.select} value={role} onChange={(e) => setRole(e.target.value as Vendor['role'])}>
                <option value="processor">{t('vendorRole.processor', 'Processor')}</option>
                <option value="third_party">{t('vendorRole.third_party', 'Third party')}</option>
                <option value="recipient">{t('vendorRole.recipient', 'Recipient')}</option>
              </select></label>
            <label className={ui.field}><span className={ui.fieldLabel}>{t('inventory.country', 'Country code')}</span>
              <input className={ui.input} value={country} maxLength={2} onChange={(e) => setCountry(e.target.value)} /></label>
          </div>
          <div className={styles.actions}>
            <button type="submit" className={ui.primaryButton} disabled={create.isPending}>{t('inventory.save', 'Save')}</button>
          </div>
        </form>
      )}
      {vendors.isPending && <TableSkeleton rows={3} />}
      {vendors.isError && <ErrorState message={toProblem(vendors.error).message} />}
      {vendors.data && (vendors.data.length === 0 ? <p className={ui.quietNotice}>{t('inventory.noVendors', 'No vendors yet.')}</p> : (
        <div className={ui.tableCard}>
          <table className={ui.table}>
            <thead><tr>
              <th scope="col">{t('inventory.vendorName', 'Vendor name')}</th>
              <th scope="col">{t('inventory.role', 'Role')}</th>
              <th scope="col">{t('inventory.country', 'Country code')}</th>
              <th scope="col">{t('inventory.listedInNotice', 'Named in privacy notice')}</th>
            </tr></thead>
            <tbody>
              {vendors.data.map((v) => (
                <tr key={v.id}>
                  <td className={ui.cellTitle}>{v.name}</td>
                  <td>{t(`vendorRole.${v.role}`, v.role)}</td>
                  <td>{v.country || '—'}</td>
                  <td>
                    {lead ? (
                      <select className={ui.select} aria-label={t('inventory.listedFor', 'Named in privacy notice: {{name}}', { name: v.name })}
                        value={v.listed_in_notice === null ? '' : String(v.listed_in_notice)}
                        onChange={(e) => e.target.value && update.mutate({ id: v.id, listed: e.target.value === 'true' })}>
                        <option value="" disabled>—</option>
                        <option value="true">{t('common.yes', 'Yes')}</option>
                        <option value="false">{t('common.no', 'No')}</option>
                      </select>
                    ) : yesNo(v.listed_in_notice, t)}
                    {v.listed_in_notice_source && <div className={ui.cellMeta}>{t(`noticeSource.${v.listed_in_notice_source}`, v.listed_in_notice_source)}</div>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}
    </>
  );
};

const Transfers: React.FC<{ lead: boolean }> = ({ lead }) => {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const transfers = useQuery({ queryKey: ['transfers'], queryFn: inventoryApi.listTransfers });
  const activities = useQuery({ queryKey: ['activities'], queryFn: inventoryApi.listActivities });
  const [activity, setActivity] = useState('');
  const [country, setCountry] = useState('');
  const [basis, setBasis] = useState<Transfer['basis']>('');
  const [error, setError] = useState('');
  const create = useMutation({
    mutationFn: inventoryApi.createTransfer,
    onSuccess: () => { setCountry(''); setError(''); qc.invalidateQueries({ queryKey: ['transfers'] }); },
    onError: (e) => setError(toProblem(e).message),
  });
  const names = Object.fromEntries((activities.data ?? []).map((a) => [a.id, a.name]));
  return (
    <>
      {lead && (
        <form className={styles.card} noValidate aria-labelledby="transfer-form"
          onSubmit={(e) => { e.preventDefault(); if (!activity || country.length !== 2) { setError(t('inventory.transferRequired', 'Choose an activity and a 2-letter country code.')); return; } create.mutate({ activity, destination_country: country, basis }); }}>
          <h2 id="transfer-form" className={ui.sectionTitle}>{t('inventory.addTransfer', 'Record a transfer abroad')}</h2>
          <FormError message={error} />
          <div className={styles.formGrid}>
            <label className={ui.field}><span className={ui.fieldLabel}>{t('inventory.activity', 'Activity')}</span>
              <select className={ui.select} value={activity} onChange={(e) => setActivity(e.target.value)}>
                <option value="">—</option>
                {activities.data?.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
              </select></label>
            <label className={ui.field}><span className={ui.fieldLabel}>{t('inventory.country', 'Country code')}</span>
              <input className={ui.input} value={country} maxLength={2} onChange={(e) => setCountry(e.target.value)} /></label>
            <label className={ui.field}><span className={ui.fieldLabel}>{t('inventory.basis', 'Basis')}</span>
              <select className={ui.select} value={basis} onChange={(e) => setBasis(e.target.value as Transfer['basis'])}>
                <option value="">—</option>
                {(['adequacy', 'explicit_consent', 'binding_contract', 'commission_permission'] as const).map((b) => (
                  <option key={b} value={b}>{t(`transferBasis.${b}`, b.replace(/_/g, ' '))}</option>
                ))}
              </select></label>
          </div>
          <div className={styles.actions}>
            <button type="submit" className={ui.primaryButton} disabled={create.isPending}>{t('inventory.save', 'Save')}</button>
          </div>
        </form>
      )}
      {transfers.isPending && <TableSkeleton rows={3} />}
      {transfers.isError && <ErrorState message={toProblem(transfers.error).message} />}
      {transfers.data && (transfers.data.length === 0 ? <p className={ui.quietNotice}>{t('inventory.noTransfers', 'No transfers recorded.')}</p> : (
        <div className={ui.tableCard}>
          <table className={ui.table}>
            <thead><tr>
              <th scope="col">{t('inventory.activity', 'Activity')}</th>
              <th scope="col">{t('inventory.country', 'Country code')}</th>
              <th scope="col">{t('inventory.basis', 'Basis')}</th>
            </tr></thead>
            <tbody>
              {transfers.data.map((x) => (
                <tr key={x.id}>
                  <td>{names[x.activity] ?? '—'}</td>
                  <td>{x.destination_country}</td>
                  <td>{x.basis ? t(`transferBasis.${x.basis}`, x.basis.replace(/_/g, ' ')) : t('inventory.noBasis', 'No basis recorded')}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}
    </>
  );
};
