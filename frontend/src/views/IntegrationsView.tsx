import React, { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { apiClient } from '../api/client';
import { Role, ScanSummary } from '../types';
import { DisclaimerNotice } from '../components/DisclaimerNotice';
import { PageHeader } from '../components/PageHeader';
import { StatusBadge } from '../components/StatusBadge';
import { TableSkeleton } from '../components/Skeleton';
import { ErrorState } from '../components/ErrorState';
import ui from '../styles/ui.module.css';
import styles from './IntegrationsView.module.css';

interface IntegrationsViewProps {
  currentRole: Role;
}

type Tab = 'checks' | 'resources' | 'devices';

export const IntegrationsView: React.FC<IntegrationsViewProps> = ({ currentRole }) => {
  const { t, i18n } = useTranslation();
  const queryClient = useQueryClient();
  const [activeTab, setActiveTab] = useState<Tab>('checks');
  const [resourceFilter, setResourceFilter] = useState('all');
  const [scanResult, setScanResult] = useState<ScanSummary | null>(null);

  const isAuditor = currentRole === 'auditor';

  // Fetch Integrations (Layer 1)
  const {
    data: integrations = [],
    isLoading: intLoading,
    isError: intError,
    refetch: refetchInt,
  } = useQuery({
    queryKey: ['integrations'],
    queryFn: apiClient.getIntegrations,
  });

  // Fetch Test Results (Layer 4)
  const {
    data: testResults = [],
    isLoading: testLoading,
    isError: testError,
    refetch: refetchTests,
  } = useQuery({
    queryKey: ['test-results'],
    queryFn: apiClient.getTestResults,
  });

  // Fetch Canonical Resources (Layer 3)
  const { data: resources = [], refetch: refetchRes } = useQuery({
    queryKey: ['resources', resourceFilter],
    queryFn: () => apiClient.getResources(resourceFilter),
  });

  // Fetch Devices (Layer 3)
  const { data: devices = [], refetch: refetchDev } = useQuery({
    queryKey: ['devices'],
    queryFn: apiClient.getDevices,
  });

  // Run pipeline scan mutation
  const scanMutation = useMutation({
    mutationFn: apiClient.runComplianceScan,
    onSuccess: (data) => {
      setScanResult(data);
      queryClient.invalidateQueries({ queryKey: ['integrations'] });
      queryClient.invalidateQueries({ queryKey: ['test-results'] });
      queryClient.invalidateQueries({ queryKey: ['resources'] });
      queryClient.invalidateQueries({ queryKey: ['devices'] });
      setTimeout(() => setScanResult(null), 8000);
    },
  });

  const formatDate = (dateStr?: string) => {
    if (!dateStr) return '—';
    try {
      return new Intl.DateTimeFormat(i18n.language, {
        dateStyle: 'short',
        timeStyle: 'short',
      }).format(new Date(dateStr));
    } catch {
      return dateStr;
    }
  };

  const isLoading = intLoading || testLoading;
  const isError = intError || testError;

  const tabs: { id: Tab; label: string }[] = [
    { id: 'checks', label: t('integrations.tabChecks', 'Automated Security Checks (Layer 4)') },
    { id: 'resources', label: t('integrations.tabResources', 'Canonical Asset Store (Layer 3)') },
    { id: 'devices', label: t('integrations.tabDevices', 'Workstation Endpoints (s.9(2)(b))') },
  ];

  return (
    <div className={ui.page}>
      <PageHeader
        title={t('integrations.title', 'Connectors & Asset Inventory')}
        description={t(
          'integrations.description',
          'Continuous metadata collection and automated technical security checks (Layers 1-4) aligned with PDPB s.9 and s.31.'
        )}
        actions={
          isAuditor ? (
            <span className={ui.tag}>{t('common.readOnlyAuditor', 'Auditor Mode (Read-Only)')}</span>
          ) : (
            <button
              type="button"
              className={ui.primaryButton}
              onClick={() => scanMutation.mutate()}
              disabled={scanMutation.isPending}
            >
              {scanMutation.isPending
                ? t('integrations.scanning', 'Scanning...')
                : t('integrations.runScan', 'Run Compliance Scan')}
            </button>
          )
        }
      />

      <DisclaimerNotice />

      {scanResult && (
        <div className={ui.successNotice} role="status">
          <strong>{t('integrations.scanComplete', 'Compliance Scan Complete:')}</strong>{' '}
          {scanResult.evaluated} checks evaluated ({scanResult.pass} passed, {scanResult.fail} failed).{' '}
          {scanResult.tasks_created} remediation tasks synchronized.
        </div>
      )}

      {/* Layer 1: connectors as feature cards */}
      <section className={styles.connectors} aria-labelledby="connectors-heading">
        <div className={styles.sectionHead}>
          <h2 id="connectors-heading" className={ui.sectionTitle}>
            {t('integrations.connectorsTitle', 'Connected systems')}
          </h2>
          <p className={ui.sectionLead}>
            {t(
              'integrations.connectorsLead',
              'Each connector reads configuration metadata only, never personal data.'
            )}
          </p>
        </div>

        <div className={styles.connectorsGrid}>
          {integrations.map((int) => (
            <article key={int.id} className={styles.connectorCard}>
              <div className={styles.connectorPreview}>
                <span className={styles.statusChip}>
                  <StatusBadge status={int.status === 'active' ? 'met' : 'gap'} />
                </span>
                <div className={styles.scopes}>
                  <span className={styles.scopesLabel}>
                    {t('integrations.scopesLabel', 'Read-only access')}
                  </span>
                  <ul className={styles.scopeList}>
                    {int.scopes.map((scope) => (
                      <li key={scope} className={styles.scope}>
                        {scope}
                      </li>
                    ))}
                  </ul>
                </div>
              </div>

              <h3 className={styles.connectorTitle}>{int.typeDisplay || int.type}</h3>

              <dl className={styles.connectorMeta}>
                <div>
                  <dt>{t('integrations.assetsMapped', 'Assets mapped')}</dt>
                  <dd>{int.resourcesCount ?? 0}</dd>
                </div>
                <div>
                  <dt>{t('integrations.lastSync', 'Last sync')}</dt>
                  <dd>{formatDate(int.lastSyncAt)}</dd>
                </div>
                <div>
                  <dt>{t('integrations.credentialRef', 'Credential reference')}</dt>
                  <dd>
                    <code className={ui.code}>{int.credentialRef}</code>
                  </dd>
                </div>
              </dl>
            </article>
          ))}
        </div>
      </section>

      {/* Layer 4 checks, Layer 3 assets and devices */}
      <section className={styles.telemetry}>
        <div className={styles.tabList} role="tablist">
          {tabs.map((tab) => (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={activeTab === tab.id}
              className={`${styles.tabButton} ${activeTab === tab.id ? styles.activeTab : ''}`.trim()}
              onClick={() => setActiveTab(tab.id)}
            >
              {tab.label}
            </button>
          ))}
        </div>

        {isLoading && <TableSkeleton rows={4} />}
        {isError && (
          <ErrorState
            title={t('error.loadFailed', 'Failed to load telemetry')}
            message={t(
              'integrations.loadFailedMessage',
              'Connector data could not be loaded. Check that the API is running, then retry.'
            )}
            onRetry={() => {
              refetchInt();
              refetchTests();
              refetchRes();
              refetchDev();
            }}
          />
        )}

        {/* Tab 1: Automated Test Results */}
        {!isLoading && !isError && activeTab === 'checks' && (
          <div className={ui.tableCard}>
            <table className={ui.table} aria-label="Automated Security Checks">
              <thead>
                <tr>
                  <th>Check Code</th>
                  <th>Security Safeguard</th>
                  <th>Target Resource</th>
                  <th>Status</th>
                  <th>Findings / Remediation</th>
                  <th>Evaluated At</th>
                </tr>
              </thead>
              <tbody>
                {testResults.map((tr) => (
                  <tr key={tr.id}>
                    <td><code className={ui.code}>{tr.testCode}</code></td>
                    <td className={`${ui.cellTitle} ${styles.safeguardCell}`}>{tr.testName}</td>
                    <td><code className={ui.code}>{tr.resourceId || 'Global'}</code></td>
                    <td>
                      <StatusBadge status={tr.status === 'pass' ? 'met' : tr.status === 'fail' ? 'gap' : 'partial'} />
                    </td>
                    <td className={styles.findingCell}>
                      <div>{tr.detailJson?.message}</div>
                      {tr.detailJson?.remediation && (
                        <div className={styles.remediation}>
                          <strong>Action:</strong> {tr.detailJson.remediation}
                        </div>
                      )}
                    </td>
                    <td className={ui.numCell}>{formatDate(tr.evaluatedAt)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {/* Tab 2: Canonical Resources */}
        {!isLoading && !isError && activeTab === 'resources' && (
          <>
            <div className={styles.filterBar}>
              <label htmlFor="resource-filter" className={ui.fieldLabel}>
                {t('integrations.filterByType', 'Filter Asset Type:')}
              </label>
              <select
                id="resource-filter"
                className={ui.select}
                value={resourceFilter}
                onChange={(e) => setResourceFilter(e.target.value)}
              >
                <option value="all">All Asset Types</option>
                <option value="storage">Storage Buckets (S3)</option>
                <option value="database">Databases (RDS)</option>
                <option value="user_account">User Accounts</option>
                <option value="device">Workstation Devices</option>
              </select>
            </div>

            <div className={ui.tableCard}>
              <table className={ui.table} aria-label="Canonical Assets">
                <thead>
                  <tr>
                    <th>Type</th>
                    <th>Asset Identifier</th>
                    <th>Name</th>
                    <th>Region</th>
                    <th>Security Metadata</th>
                    <th>Last Seen</th>
                  </tr>
                </thead>
                <tbody>
                  {resources.map((res) => (
                    <tr key={res.id}>
                      <td><span className={ui.tag}>{res.type}</span></td>
                      <td><code className={ui.code}>{res.externalId}</code></td>
                      <td className={ui.cellTitle}>{res.name || '—'}</td>
                      <td>{res.region || '—'}</td>
                      <td className={styles.metaCell}>
                        {res.type === 'storage' && (
                          <span>Encrypted: {res.stateJson?.encrypted ? 'Yes' : 'No'} | Public Block: {res.stateJson?.public_access_blocked ? 'Yes' : 'No'}</span>
                        )}
                        {res.type === 'database' && (
                          <span>Engine: {res.stateJson?.engine} | Storage Encrypted: {res.stateJson?.storage_encrypted ? 'Yes' : 'No'}</span>
                        )}
                        {res.type === 'user_account' && (
                          <span>MFA: {res.stateJson?.mfa_enabled ? 'Enforced' : 'Disabled'} | Inactive: {res.stateJson?.days_since_last_login}d</span>
                        )}
                        {res.type === 'device' && (
                          <span>OS: {res.stateJson?.os} | Disk Encrypted: {res.stateJson?.disk_encrypted ? 'Yes' : 'No'}</span>
                        )}
                      </td>
                      <td className={ui.numCell}>{formatDate(res.lastSeen)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}

        {/* Tab 3: Devices Fleet */}
        {!isLoading && !isError && activeTab === 'devices' && (
          <div className={ui.tableCard}>
            <table className={ui.table} aria-label="Monitored Workstation Devices">
              <thead>
                <tr>
                  <th>Hostname</th>
                  <th>Serial Number</th>
                  <th>OS & Version</th>
                  <th>Disk Encryption (s.9(2)(b))</th>
                  <th>Screen Lock (s.9(2)(b))</th>
                  <th>Assigned Personnel</th>
                  <th>Agent Check-in</th>
                </tr>
              </thead>
              <tbody>
                {devices.map((dev) => (
                  <tr key={dev.id}>
                    <td className={ui.cellTitle}>{dev.hostname}</td>
                    <td><code className={ui.code}>{dev.serialNumber || '—'}</code></td>
                    <td>{dev.os} ({dev.osVersion})</td>
                    <td>
                      <StatusBadge status={dev.diskEncrypted ? 'met' : 'gap'} />
                    </td>
                    <td>
                      <StatusBadge status={dev.screenLock ? 'met' : 'gap'} />
                    </td>
                    <td>{dev.personName || '—'}</td>
                    <td className={ui.numCell}>{formatDate(dev.agentLastCheck)}</td>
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
