import { http } from './http';
import type { Clock } from './privacyOps';

export type ResultStatus = 'pass' | 'partial' | 'fail' | 'needs_evidence' | 'pending_commission';

export interface Dashboard {
  assessment_id: string | null;
  framework_version?: string;
  readiness_pct: number | null;
  weighted_score: number | null;
  status_counts: Partial<Record<ResultStatus, number>>;
  open_findings: number;
  top_risks: { requirement_id: string; ref: string; title: string; status: ResultStatus; risk_band: string; risk_score: number }[];
  by_chapter: { area: string; counts: Partial<Record<ResultStatus, number>> }[];
  mismatch_count: number;
  trend: { assessment_id: string; started_at: string; readiness_pct: number; weighted_score: number }[];
  integrations: { id: string; type: string; status: string; last_sync_at: string | null; last_error: string }[];
  devices: { total: number; encrypted: number; not_encrypted: number; stale: number };
  open_breaches: { id: string; reference: string; status: string; clock: Clock; notified: boolean }[];
  open_requests: { id: string; reference: string; type: string; status: string; clock: Clock }[];
  disclaimer: string;
}

export interface ReportRecord {
  id: string;
  assessment: string;
  language: 'en' | 'ur';
  status: 'pending' | 'ready' | 'failed';
  sha256: string;
  size_bytes: number;
  page_count: number;
  error: string;
  created_by: string | null;
  created_at: string;
}

export interface AlertRecord {
  id: string;
  type: 'clock' | 'check_failed' | 'mismatch' | 'device_stale' | 'connector_error' | 'evidence_expiring';
  severity: 'info' | 'warning' | 'critical';
  title: string;
  message: string;
  object_type: string;
  object_id: string;
  created_at: string;
  read: boolean;
}
export const ALERT_TYPES: AlertRecord['type'][] = ['clock', 'check_failed', 'mismatch', 'device_stale',
  'connector_error', 'evidence_expiring'];

export const reportingApi = {
  getDashboard: async () => (await http.get<Dashboard>('/dashboard')).data,
  listReports: async () => (await http.get<ReportRecord[]>('/reports')).data,
  generateReport: async (assessmentId: string, language: 'en' | 'ur') =>
    (await http.post<ReportRecord>(`/assessments/${assessmentId}/report`, { language })).data,
  listAlerts: async () => (await http.get<AlertRecord[]>('/alerts')).data,
  markRead: async (id: string) => {
    await http.post(`/alerts/${id}/read`);
  },
  getPreferences: async () => (await http.get<{ email_types: string[] }>('/alerts/preferences')).data,
  setPreferences: async (email_types: string[]) =>
    (await http.put<{ email_types: string[] }>('/alerts/preferences', { email_types })).data,
};

export const reportDownloadUrl = (id: string) => `/api/v1/reports/${id}/download`;
