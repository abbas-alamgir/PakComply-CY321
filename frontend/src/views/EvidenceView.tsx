import React, { useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { DocumentRecord, resultsApi } from '../api/compliance';
import { toProblem } from '../api/http';
import { Role } from '../types';
import { PageHeader } from '../components/PageHeader';
import { DisclaimerNotice } from '../components/DisclaimerNotice';
import { ErrorState } from '../components/ErrorState';
import { EmptyState } from '../components/EmptyState';
import { TableSkeleton } from '../components/Skeleton';
import { FormError } from '../auth/forms';
import ui from '../styles/ui.module.css';
import styles from './EvidenceView.module.css';

const ACCEPT = '.pdf,.png,.jpg,.jpeg,.docx';
const DOC_TYPES: DocumentRecord['type'][] = ['policy', 'notice', 'procedure', 'contract', 'training', 'report'];

const size = (bytes: number) =>
  bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;

/** Fetches a 5-minute signed link and starts the download. */
const downloadEvidence = async (id: string) => {
  window.location.assign(await resultsApi.evidenceLink(id));
};

const UploadForm: React.FC = () => {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const fileRef = useRef<HTMLInputElement>(null);
  const [title, setTitle] = useState('');
  const [control, setControl] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  const upload = useMutation({
    mutationFn: resultsApi.uploadEvidence,
    onSuccess: () => {
      setTitle('');
      setControl('');
      if (fileRef.current) fileRef.current.value = '';
      setDone(true);
      queryClient.invalidateQueries({ queryKey: ['evidence'] });
      queryClient.invalidateQueries({ queryKey: ['checklist'] });
    },
    onError: (err) => {
      const p = toProblem(err);
      setError(p.fields.file?.[0] ?? p.fields.control_code?.[0] ?? p.message);
    },
  });

  const onSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setDone(false);
    const file = fileRef.current?.files?.[0];
    if (!file) {
      setError(t('evidence.chooseFile', 'Choose a file to upload.'));
      return;
    }
    upload.mutate({ file, title, control_code: control.trim() });
  };

  return (
    <form className={styles.card} onSubmit={onSubmit} noValidate aria-labelledby="upload-heading">
      <h2 id="upload-heading" className={ui.sectionTitle}>
        {t('evidence.uploadTitle', 'Upload evidence')}
      </h2>
      <p className={ui.fieldHint}>
        {t('evidence.uploadHint', 'PDF, PNG, JPEG or Word, up to 20 MB. Evidence is kept unchanged with its SHA-256 fingerprint; it cannot be edited or deleted.')}
      </p>
      <FormError message={error} />
      <div className={styles.formGrid}>
        <label className={ui.field}>
          <span className={ui.fieldLabel}>{t('evidence.file', 'File')}</span>
          <input ref={fileRef} type="file" accept={ACCEPT} className={styles.fileInput} />
        </label>
        <label className={ui.field}>
          <span className={ui.fieldLabel}>{t('evidence.titleLabel', 'Title')}</span>
          <input className={ui.input} value={title} maxLength={255} onChange={(e) => setTitle(e.target.value)} />
        </label>
        <label className={ui.field}>
          <span className={ui.fieldLabel}>{t('evidence.control', 'Control code (optional)')}</span>
          <input
            className={ui.input}
            value={control}
            placeholder="C-SEC-MFA"
            onChange={(e) => setControl(e.target.value)}
          />
        </label>
      </div>
      <div className={styles.actions}>
        <button type="submit" className={ui.primaryButton} disabled={upload.isPending}>
          {upload.isPending ? t('evidence.uploading', 'Uploading…') : t('evidence.uploadButton', 'Upload evidence')}
        </button>
        {done && (
          <span className={ui.successNotice} role="status">
            {t('common.uploaded', 'Evidence uploaded')}
          </span>
        )}
      </div>
    </form>
  );
};

const DocumentForm: React.FC = () => {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const fileRef = useRef<HTMLInputElement>(null);
  const [title, setTitle] = useState('');
  const [type, setType] = useState<DocumentRecord['type']>('policy');
  const [version, setVersion] = useState('1.0');
  const [requiresAcceptance, setRequiresAcceptance] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const create = useMutation({
    mutationFn: resultsApi.createDocument,
    onSuccess: () => {
      setTitle('');
      if (fileRef.current) fileRef.current.value = '';
      queryClient.invalidateQueries({ queryKey: ['documents'] });
    },
    onError: (err) => {
      const p = toProblem(err);
      setError(p.fields.title?.[0] ?? p.fields.file?.[0] ?? p.message);
    },
  });

  const onSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!title.trim()) {
      setError(t('documents.titleRequired', 'Enter a title.'));
      return;
    }
    create.mutate({ title, type, version, requires_acceptance: requiresAcceptance, file: fileRef.current?.files?.[0] });
  };

  return (
    <form className={styles.card} onSubmit={onSubmit} noValidate aria-labelledby="doc-form-heading">
      <h3 id="doc-form-heading" className={styles.cardTitle}>
        {t('documents.add', 'Add a document')}
      </h3>
      <FormError message={error} />
      <div className={styles.formGrid}>
        <label className={ui.field}>
          <span className={ui.fieldLabel}>{t('evidence.titleLabel', 'Title')}</span>
          <input className={ui.input} value={title} onChange={(e) => setTitle(e.target.value)} />
        </label>
        <label className={ui.field}>
          <span className={ui.fieldLabel}>{t('documents.type', 'Type')}</span>
          <select className={ui.select} value={type} onChange={(e) => setType(e.target.value as DocumentRecord['type'])}>
            {DOC_TYPES.map((d) => (
              <option key={d} value={d}>
                {t(`documents.types.${d}`, d)}
              </option>
            ))}
          </select>
        </label>
        <label className={ui.field}>
          <span className={ui.fieldLabel}>{t('documents.version', 'Version')}</span>
          <input className={ui.input} value={version} onChange={(e) => setVersion(e.target.value)} />
        </label>
        <label className={ui.field}>
          <span className={ui.fieldLabel}>{t('evidence.file', 'File')}</span>
          <input ref={fileRef} type="file" accept={ACCEPT} className={styles.fileInput} />
        </label>
      </div>
      <label className={styles.checkbox}>
        <input
          type="checkbox"
          className={ui.choiceInput}
          checked={requiresAcceptance}
          onChange={(e) => setRequiresAcceptance(e.target.checked)}
        />
        {t('documents.requiresAcceptance', 'Staff must read and accept it')}
      </label>
      <div className={styles.actions}>
        <button type="submit" className={ui.secondaryButton} disabled={create.isPending}>
          {t('documents.save', 'Save as draft')}
        </button>
      </div>
    </form>
  );
};

interface EvidenceViewProps {
  currentRole: Role;
}

export const EvidenceView: React.FC<EvidenceViewProps> = ({ currentRole }) => {
  const { t, i18n } = useTranslation();
  const queryClient = useQueryClient();
  const isLead = currentRole === 'admin' || currentRole === 'dpo';
  const canUpload = isLead || currentRole === 'engineer';
  const canAccept = currentRole !== 'auditor';

  const evidenceQuery = useQuery({ queryKey: ['evidence'], queryFn: resultsApi.listEvidence });
  const documentsQuery = useQuery({ queryKey: ['documents'], queryFn: resultsApi.listDocuments });
  const refreshDocs = () => queryClient.invalidateQueries({ queryKey: ['documents'] });
  const approve = useMutation({ mutationFn: resultsApi.approveDocument, onSuccess: refreshDocs });
  const accept = useMutation({ mutationFn: resultsApi.acceptDocument, onSuccess: refreshDocs });
  const [downloadError, setDownloadError] = useState<string | null>(null);

  const evidence = evidenceQuery.data ?? [];
  const documents = documentsQuery.data ?? [];
  const fmt = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString(i18n.language) : '—');
  const actionError = approve.error ?? accept.error;

  return (
    <div className={ui.page}>
      <PageHeader
        title={t('evidence.title', 'Evidence vault')}
        description={t(
          'evidence.description',
          'Write-once evidence with SHA-256 fingerprints, plus the policies and procedures your staff must accept.',
        )}
      />
      <DisclaimerNotice />

      {canUpload && <UploadForm />}

      <section className={styles.section} aria-labelledby="evidence-list-heading">
        <h2 id="evidence-list-heading" className={ui.sectionTitle}>
          {t('evidence.listTitle', 'Stored evidence')}
        </h2>
        <FormError message={downloadError} />
        {evidenceQuery.isPending && <TableSkeleton rows={4} />}
        {evidenceQuery.isError && <ErrorState message={toProblem(evidenceQuery.error).message} />}
        {evidenceQuery.isSuccess && evidence.length === 0 && (
          <EmptyState
            title={t('evidence.emptyTitle', 'No evidence uploaded')}
            description={t('evidence.emptyDesc', 'Upload policies, screenshots or audit records to support your answers.')}
          />
        )}
        {evidence.length > 0 && (
          <div className={ui.tableCard}>
            <table className={ui.table}>
              <thead>
                <tr>
                  <th scope="col">{t('evidence.titleLabel', 'Title')}</th>
                  <th scope="col">{t('evidence.linked', 'Linked to')}</th>
                  <th scope="col">{t('evidence.captured', 'Captured')}</th>
                  <th scope="col">{t('evidence.keepUntil', 'Kept until')}</th>
                  <th scope="col">{t('evidence.fingerprint', 'SHA-256')}</th>
                  <th scope="col">
                    <span className="sr-only">{t('assessment.actions', 'Actions')}</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {evidence.map((e) => (
                  <tr key={e.id}>
                    <td>
                      <div className={ui.cellTitle}>{e.title || e.file_name}</div>
                      <div className={ui.cellMeta}>
                        {e.file_name} · {size(e.file_size)} · {e.uploaded_by_name}
                      </div>
                    </td>
                    <td>{e.control_code || e.requirement || '—'}</td>
                    <td className={ui.numCell}>{fmt(e.captured_at)}</td>
                    <td className={ui.numCell}>{fmt(e.retention_until)}</td>
                    <td>
                      <span className={ui.code} title={e.hash}>
                        {e.hash.slice(0, 12)}…
                      </span>
                    </td>
                    <td>
                      <button
                        type="button"
                        className={`${ui.secondaryButton} ${ui.compact}`}
                        aria-label={t('evidence.downloadFor', 'Download {{name}}', { name: e.title || e.file_name })}
                        onClick={() => {
                          setDownloadError(null);
                          downloadEvidence(e.id).catch((err) => setDownloadError(toProblem(err).message));
                        }}
                      >
                        {t('evidence.download', 'Download')}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className={styles.section} aria-labelledby="documents-heading">
        <h2 id="documents-heading" className={ui.sectionTitle}>
          {t('documents.title', 'Documents and policies')}
        </h2>
        {isLead && <DocumentForm />}
        {actionError && <FormError message={toProblem(actionError).message} />}
        {documentsQuery.isError && <ErrorState message={toProblem(documentsQuery.error).message} />}
        {documentsQuery.isSuccess && documents.length === 0 && (
          <p className={ui.quietNotice}>{t('documents.empty', 'No documents yet.')}</p>
        )}
        {documents.length > 0 && (
          <div className={ui.tableCard}>
            <table className={ui.table}>
              <thead>
                <tr>
                  <th scope="col">{t('evidence.titleLabel', 'Title')}</th>
                  <th scope="col">{t('documents.type', 'Type')}</th>
                  <th scope="col">{t('documents.statusLabel', 'Status')}</th>
                  <th scope="col">{t('documents.accepted', 'Accepted by')}</th>
                  <th scope="col">
                    <span className="sr-only">{t('assessment.actions', 'Actions')}</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {documents.map((d) => (
                  <tr key={d.id}>
                    <td>
                      <div className={ui.cellTitle}>{d.title}</div>
                      <div className={ui.cellMeta}>v{d.version}</div>
                    </td>
                    <td>{t(`documents.types.${d.type}`, d.type)}</td>
                    <td>{t(`documents.status.${d.status}`, d.status)}</td>
                    <td className={ui.numCell}>{d.requires_acceptance ? d.acceptance_count : '—'}</td>
                    <td>
                      {isLead && d.status === 'draft' && (
                        <button
                          type="button"
                          className={`${ui.secondaryButton} ${ui.compact}`}
                          onClick={() => approve.mutate(d.id)}
                          aria-label={t('documents.approveFor', 'Approve {{title}}', { title: d.title })}
                        >
                          {t('documents.approve', 'Approve')}
                        </button>
                      )}
                      {canAccept && d.status === 'approved' && d.requires_acceptance && !d.accepted_by_me && (
                        <button
                          type="button"
                          className={`${ui.primaryButton} ${ui.compact}`}
                          onClick={() => accept.mutate(d.id)}
                          aria-label={t('documents.acceptFor', 'I have read and accept {{title}}', { title: d.title })}
                        >
                          {t('documents.accept', 'I have read and accept it')}
                        </button>
                      )}
                      {d.accepted_by_me && <span className={ui.tag}>{t('documents.youAccepted', 'You accepted this')}</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
};
