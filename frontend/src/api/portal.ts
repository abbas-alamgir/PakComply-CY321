import { http } from './http';

export interface AuditorGrant {
  id: string;
  user: string;
  user_email: string;
  scope: string[];
  starts_at: string;
  expires_at: string;
  granted_by_email: string;
  revoked_at: string | null;
  state: 'active' | 'scheduled' | 'expired' | 'revoked';
  created_at: string;
}

export interface TrustPageSettings {
  enabled: boolean;
  slug: string;
  headline: string;
  contact_email: string;
  published_controls: string[];
  updated_at: string | null;
  public_url: string;
}

export interface PublicTrust {
  organisation: string;
  headline: string;
  contact_email: string;
  updated_at: string;
  assessed_at: string | null;
  controls: { code: string; name: string; type: string; status: string }[];
  disclaimer: string;
}

export interface Deletion {
  scheduled: boolean;
  scheduled_for: string | null;
  requested_at: string | null;
}

export interface OrgUser {
  id: string;
  email: string;
  name: string;
  role: string;
}

const rows = <T,>(data: T[] | { results: T[] }) => (Array.isArray(data) ? data : data.results);

export const portalApi = {
  grants: async () => (await http.get<AuditorGrant[]>('/auditor-grants')).data,
  createGrant: async (body: { user: string; scope: string[]; expires_at: string }) =>
    (await http.post<AuditorGrant>('/auditor-grants', body)).data,
  revokeGrant: async (id: string) => { await http.delete(`/auditor-grants/${id}`); },
  auditors: async () =>
    rows((await http.get<OrgUser[] | { results: OrgUser[] }>('/users')).data).filter((u) => u.role === 'auditor'),
  trustPage: async () => (await http.get<TrustPageSettings>('/trust-page')).data,
  saveTrustPage: async (body: Omit<TrustPageSettings, 'updated_at' | 'public_url'>) =>
    (await http.put<TrustPageSettings>('/trust-page', body)).data,
  publicTrust: async (slug: string) => (await http.get<PublicTrust>(`/public/trust/${encodeURIComponent(slug)}`)).data,
  exportData: async () => (await http.get<Blob>('/org/export', { responseType: 'blob' })).data,
  deletion: async () => (await http.get<Deletion>('/org/deletion')).data,
  scheduleDeletion: async (confirm_name: string) => (await http.post<Deletion>('/org/deletion', { confirm_name })).data,
  cancelDeletion: async () => { await http.delete('/org/deletion'); },
  org: async () => (await http.get<{ ai_rewording: boolean; ai_available: boolean; name: string }>('/org')).data,
  setAiRewording: async (ai_rewording: boolean) => (await http.patch('/org', { ai_rewording })).data,
};
