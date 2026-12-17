import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { REFUSAL_GROUNDS, REQUEST_TYPES, privacyApi, type RequestType, type SubjectRequest } from '../api/privacyOps';
import { toProblem } from '../api/http';
import type { Role } from '../types';
import { PageHeader } from '../components/PageHeader';
import { ErrorState } from '../components/ErrorState';
import { TableSkeleton } from '../components/Skeleton';
import { ClockBar } from '../components/ClockBar';
import { FormError } from '../auth/forms';
import ui from '../styles/ui.module.css';
import styles from './EvidenceView.module.css';

const label = (s: string) => s.replace(/_/g, ' ');

export const RequestsView: React.FC<{ currentRole: Role }> = ({ currentRole }) => {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const lead = currentRole === 'admin' || currentRole === 'dpo';
  const requests = useQuery({ queryKey: ['requests'], queryFn: privacyApi.listRequests });
  const [type, setType] = useState<RequestType>('access');
  const [error, setError] = useState('');
  const create = useMutation({
    mutationFn: privacyApi.createRequest,
    onSuccess: () => { setError(''); qc.invalidateQueries({ queryKey: ['requests'] }); },
    onError: (e) => setError(toProblem(e).message),
  });
  return (
    <div className={ui.page}>
      <PageHeader title={t('requests.title', 'Data subject requests')}
        description={t('requests.description', 'Track requests against their legal deadlines. Requesters are identified by a reference only.')} />
      {lead && (
        <form className={styles.card} noValidate aria-labelledby="request-form" onSubmit={(e) => { e.preventDefault(); create.mutate({ type }); }}>
          <h2 id="request-form" className={ui.sectionTitle}>{t('requests.add', 'Log a request received now')}</h2>
          <FormError message={error} />
          <label className={ui.field}><span className={ui.fieldLabel}>{t('requests.type', 'Type')}</span>
            <select className={ui.select} value={type} onChange={(e) => setType(e.target.value as RequestType)}>
              {REQUEST_TYPES.map((x) => <option key={x} value={x}>{t(`requestType.${x}`, label(x))}</option>)}
            </select></label>
          <div className={styles.actions}>
            <button type="submit" className={ui.primaryButton} disabled={create.isPending}>{t('requests.save', 'Log request')}</button>
          </div>
        </form>
      )}
      {requests.isPending && <TableSkeleton rows={3} />}
      {requests.isError && <ErrorState message={toProblem(requests.error).status === 403
        ? t('requests.noAccess', 'Your role cannot view requests.') : toProblem(requests.error).message} />}
      {requests.data?.length === 0 && <p className={ui.quietNotice}>{t('requests.none', 'No requests logged.')}</p>}
      {requests.data && requests.data.length > 0 && (
        <div className={ui.tableCard}>
          <table className={ui.table}>
            <thead><tr>
              <th scope="col">{t('requests.reference', 'Reference')}</th>
              <th scope="col">{t('requests.type', 'Type')}</th>
              <th scope="col">{t('requests.status', 'Status')}</th>
              <th scope="col">{t('requests.deadline', 'Deadline')}</th>
              {lead && <th scope="col">{t('requests.actions', 'Actions')}</th>}
            </tr></thead>
            <tbody>
              {requests.data.map((r) => (
                <tr key={r.id}>
                  <td className={ui.cellTitle}>{r.reference}</td>
                  <td>{t(`requestType.${r.type}`, label(r.type))}</td>
                  <td><span className={ui.tag}>{t(`requestStatus.${r.status}`, r.status)}</span>
                    {r.refusal_reason && <div className={ui.cellMeta}>{t(`refusal.${r.refusal_reason}`, label(r.refusal_reason))}</div>}</td>
                  <td><ClockBar clock={r.clock} stopped={Boolean(r.closed_at)}
                    label={t('requests.clockFor', 'Deadline for {{ref}}', { ref: r.reference })} />
                    <div className={ui.cellMeta}>{new Date(r.effective_due_at).toLocaleDateString()}</div></td>
                  {lead && <td>{!r.closed_at && <RequestActions request={r} />}</td>}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};

type Action = '' | 'complete' | 'refuse' | 'extend';

const RequestActions: React.FC<{ request: SubjectRequest }> = ({ request }) => {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [action, setAction] = useState<Action>('');
  const [text, setText] = useState('');
  const [ground, setGround] = useState('');
  const [error, setError] = useState('');
  const canExtend = request.status === 'open' && (request.type === 'access' || request.type === 'correction');
  const run = useMutation({
    mutationFn: async () => {
      if (action === 'complete') return privacyApi.updateRequest(request.id, { status: 'completed', outcome: text });
      if (action === 'refuse') return privacyApi.updateRequest(request.id, { status: 'refused', refusal_reason: ground });
      return privacyApi.extendRequest(request.id, { extension_reason: text, commission_notified_at: new Date().toISOString() });
    },
    onSuccess: () => { setAction(''); setText(''); setError(''); qc.invalidateQueries({ queryKey: ['requests'] }); },
    onError: (e) => setError(toProblem(e).message),
  });
  return (
    <div>
      <label className={ui.field}><span className={ui.fieldLabel}>{t('requests.action', 'Action for {{ref}}', { ref: request.reference })}</span>
        <select className={ui.select} value={action} onChange={(e) => setAction(e.target.value as Action)}>
          <option value="">—</option>
          <option value="complete">{t('requests.complete', 'Complete')}</option>
          <option value="refuse">{t('requests.refuse', 'Refuse')}</option>
          {canExtend && <option value="extend">{t('requests.extend', 'Extend by 14 days')}</option>}
        </select></label>
      {(action === 'complete' || action === 'extend') && (
        <label className={ui.field}><span className={ui.fieldLabel}>
          {action === 'complete' ? t('requests.outcome', 'What was done') : t('requests.extensionReason', 'Reason (the Commission is notified now)')}</span>
          <input className={ui.input} value={text} onChange={(e) => setText(e.target.value)} /></label>
      )}
      {action === 'refuse' && (
        <label className={ui.field}><span className={ui.fieldLabel}>{t('requests.ground', 'Ground for refusal')}</span>
          <select className={ui.select} value={ground} onChange={(e) => setGround(e.target.value)}>
            <option value="">—</option>
            {REFUSAL_GROUNDS.map((g) => <option key={g} value={g}>{t(`refusal.${g}`, label(g))}</option>)}
          </select></label>
      )}
      <FormError message={error} />
      {action && <button type="button" className={ui.primaryButton} disabled={run.isPending} onClick={() => run.mutate()}>
        {t('requests.confirm', 'Confirm')}</button>}
    </div>
  );
};
