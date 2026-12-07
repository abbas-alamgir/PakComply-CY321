import React, { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { apiClient } from '../api/client';
import { Role, ScanSummary } from '../types';
import { DisclaimerNotice } from '../components/DisclaimerNotice';
import { StatusBadge } from '../components/StatusBadge';
import { TableSkeleton } from '../components/Skeleton';
import { ErrorState } from '../components/ErrorState';
import styles from './IntegrationsView.module.css';

interface IntegrationsViewProps {
  currentRole: Role;
}

export const IntegrationsView: React.FC<IntegrationsViewProps> = ({ currentRole }) => {
  const { t, i18n } = useTranslation();
  const queryClient = useQueryClient();
  const [activeTab, setActiveTab] = useState<'checks' | 'resources' | 'devices'>('checks');
  const [resourceFilter, setResourceFilter] = useState('all');
  const [scanResult, setScanResult] = useState<ScanSummary | null>(null);

  const isReviewer = currentRole === 'reviewer' || currentRole === 'auditor';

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
  const {
    data: resources = [],
    isLoading: resLoading,
    isError: resError,
    refetch: refetchRes,
  } = useQuery({
    queryKey: ['resources', resourceFilter],
    queryFn: () => apiClient.getResources(resourceFilter),
  });

  // Fetch Devices (Layer 3)
  const {
    data: devices = [],
    isLoading: devLoading,
    isError: devError,
    refetch: refetchDev,
  } = useQuery({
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

  return (
    <div className={styles.viewContainer}>
      <header className={styles.pageHeader}>
        <div>
          <h1 className={styles.pageTitle}>{t('integrations.title', 'Connectors & Asset Inventory')}</h1>
          <p className={styles.pageDescription}>
            {t(
              'integrations.description',
              'Continuous metadata collection and automated technical security checks (Layers 1-4) aligned with PDPB s.9 and s.31.'
            )}
          </p>
        </div>

        <div className={styles.headerActions}>
          {isReviewer ? (
            <span className={styles.auditorBadge}>
              {t('common.readOnlyAuditor', 'Auditor Mode (Read-Only)')}
            </span>
          ) : (
            <button
              type="button"
              className={styles.scanBtn}
              onClick={() => scanMutation.mutate()}
              disabled={scanMutation.isPending}
            >
              {scanMutation.isPending
                ? t('integrations.scanning', 'Scanning...')
                : t('integrations.runScan', 'Run Compliance Scan')}
            </button>
          )}
        </div>
      </header>

      <DisclaimerNotice />

      {scanResult && (
        <div className={styles.scanAlert} role="status">
          <strong>{t('integrations.scanComplete', 'Compliance Scan Complete:')}</strong>{' '}
          {scanResult.evaluated} checks evaluated ({scanResult.pass} passed, {scanResult.fail} failed).{' '}
          {scanResult.tasks_created} remediation tasks synchronized.
        </div>
      )}

      {/* Layer 1: Connectors Grid */}
      <section aria-labelledby="connectors-heading">
        <h2 id="connectors-heading" className="sr-only">Connected Providers</h2>
        <div className={styles.connectorsGrid}>
          {integrations.map((int) => (
            <div key={int.id} className={styles.connectorCard}>
              <div className={styles.connectorHeader}>
                <span className={styles.connectorTitle}>{int.typeDisplay || int.type}</span>
                <StatusBadge status={int.status === 'active' ? 'met' : 'gap'} />
              </div>
              <div className={styles.connectorMeta}>
                <div><strong>Credential Ref:</strong> <span className={styles.mono}>{int.credentialRef}</span></div>
                <div><strong>Last Sync:</strong> {formatDate(int.lastSyncAt)}</div>
                <div><strong>Canonical Assets:</strong> {int.resourcesCount ?? 0} mapped</div>
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* Tabs for Layer 4 Checks vs Layer 3 Assets vs Devices */}
      <div className={styles.tabsContainer}>
        <div className={styles.tabList} role="tablist">
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'checks'}
            className={`${styles.tabButton} ${activeTab === 'checks' ? styles.activeTab : ''}`}
            onClick={() => setActiveTab('checks')}
          >
            {t('integrations.tabChecks', 'Automated Security Checks (Layer 4)')}
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'resources'}
            className={`${styles.tabButton} ${activeTab === 'resources' ? styles.activeTab : ''}`}
            onClick={() => setActiveTab('resources')}
          >
            {t('integrations.tabResources', 'Canonical Asset Store (Layer 3)')}
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'devices'}
            className={`${styles.tabButton} ${activeTab === 'devices' ? styles.activeTab : ''}`}
            onClick={() => setActiveTab('devices')}
          >
            {t('integrations.tabDevices', 'Workstation Endpoints (s.9(2)(b))')}
          </button>
        </div>

        <div className={styles.tabContent}>
          {isLoading && <TableSkeleton rows={4} />}
          {isError && (
            <ErrorState
              title={t('error.loadFailed', 'Failed to load telemetry')}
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
            <div className={styles.tableWrapper}>
              <table className={styles.dataTable} aria-label="Automated Security Checks">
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
                      <td><span className={styles.mono}>{tr.testCode}</span></td>
                      <td><strong>{tr.testName}</strong></td>
                      <td><span className={styles.mono}>{tr.resourceId || 'Global'}</span></td>
                      <td>
                        <StatusBadge status={tr.status === 'pass' ? 'met' : tr.status === 'fail' ? 'gap' : 'partial'} />
                      </td>
                      <td>
                        <div>{tr.detailJson?.message}</div>
                        {tr.detailJson?.remediation && (
                          <div style={{ color: '#b91c1c', fontSize: '0.8rem', marginTop: '4px' }}>
                            <strong>Action:</strong> {tr.detailJson.remediation}
                          </div>
                        )}
                      </td>
                      <td>{formatDate(tr.evaluatedAt)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {/* Tab 2: Canonical Resources */}
          {!isLoading && !isError && activeTab === 'resources' && (
            <div>
              <div className={styles.filterBar}>
                <label htmlFor="resource-filter" className={styles.filterLabel}>
                  {t('integrations.filterByType', 'Filter Asset Type:')}
                </label>
                <select
                  id="resource-filter"
                  className={styles.selectInput}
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

              <div className={styles.tableWrapper}>
                <table className={styles.dataTable} aria-label="Canonical Assets">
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
                        <td><span className={styles.mono}>{res.type}</span></td>
                        <td><span className={styles.mono}>{res.externalId}</span></td>
                        <td><strong>{res.name || '—'}</strong></td>
                        <td>{res.region || '—'}</td>
                        <td>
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
                        <td>{formatDate(res.lastSeen)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* Tab 3: Devices Fleet */}
          {!isLoading && !isError && activeTab === 'devices' && (
            <div className={styles.tableWrapper}>
              <table className={styles.dataTable} aria-label="Monitored Workstation Devices">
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
                      <td><strong>{dev.hostname}</strong></td>
                      <td><span className={styles.mono}>{dev.serialNumber || '—'}</span></td>
                      <td>{dev.os} ({dev.osVersion})</td>
                      <td>
                        <StatusBadge status={dev.diskEncrypted ? 'met' : 'gap'} />
                      </td>
                      <td>
                        <StatusBadge status={dev.screenLock ? 'met' : 'gap'} />
                      </td>
                      <td>{dev.personName || '—'}</td>
                      <td>{formatDate(dev.agentLastCheck)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
