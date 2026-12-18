import { http } from './http';

export type ConnectorType = 'google_workspace' | 'microsoft365' | 'aws';
export type Health = 'ok' | 'stale' | 'error' | 'disabled' | 'not_run';

export interface ConnectorRun {
  id: string;
  trigger: 'schedule' | 'manual';
  status: 'running' | 'success' | 'error';
  started_at: string;
  finished_at: string | null;
  summary_json: Record<string, number>;
  error: string;
}

export interface IntegrationRecord {
  id: string;
  type: ConnectorType;
  type_display: string;
  status: string;
  health: Health;
  schedule: 'daily' | 'manual';
  has_credential: boolean;
  config_json: { admin_email?: string; max_admins?: number; regions?: string[] };
  last_sync_at: string | null;
  last_run_at: string | null;
  last_error: string;
  resources_count: number;
  last_run: ConnectorRun | null;
}

export interface NewIntegration {
  type: ConnectorType;
  credential: Record<string, string>;
  config_json: IntegrationRecord['config_json'];
  schedule: 'daily' | 'manual';
}

export const integrationsApi = {
  list: async () => (await http.get<IntegrationRecord[]>('/integrations')).data,
  create: async (body: NewIntegration) => (await http.post<IntegrationRecord>('/integrations', body)).data,
  run: async (id: string) => (await http.post<IntegrationRecord>(`/integrations/${id}/run`)).data,
  update: async (id: string, body: Partial<NewIntegration> & { enabled?: boolean }) =>
    (await http.patch<IntegrationRecord>(`/integrations/${id}`, body)).data,
  disable: async (id: string) => { await http.delete(`/integrations/${id}`); },
};
