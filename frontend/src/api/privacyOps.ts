import { http } from './http';

export interface Clock {
  start: string;
  due: string;
  elapsed_pct: number;
  remaining_seconds: number;
  overdue: boolean;
  reached: string[];
}

export interface Breach {
  id: string;
  reference: string;
  detected_at: string;
  aware_at: string;
  description: string;
  data_categories: string[];
  approx_subjects: number | null;
  approx_records: number | null;
  consequences: string;
  measures: string;
  commission_notified_at: string | null;
  subjects_notified_at: string | null;
  delay_reason: string;
  status: 'open' | 'notified' | 'closed';
  owner: string | null;
  notification_approved_at: string | null;
  notification_approved_by: string | null;
  closed_at: string | null;
  clock: Clock;
  created_at: string;
  updated_at: string;
}
export type BreachInput = Partial<Pick<Breach, 'detected_at' | 'aware_at' | 'description' | 'approx_subjects' |
  'approx_records' | 'consequences' | 'measures' | 'commission_notified_at' | 'subjects_notified_at' |
  'delay_reason' | 'status'>>;

export interface NotificationDraft {
  items: { nature: string; dpo_contact: string; consequences: string; measures: string };
  text: string;
  approved_at: string | null;
  approved_by: string | null;
}

export type RequestType = 'access' | 'correction' | 'erasure' | 'withdraw_consent' | 'object' | 'portability' |
  'automated_decision' | 'grievance';
export const REQUEST_TYPES: RequestType[] = ['access', 'correction', 'erasure', 'withdraw_consent', 'object',
  'portability', 'automated_decision', 'grievance'];
export const REFUSAL_GROUNDS = ['identity_not_verified', 'insufficient_information', 'third_party_data',
  'prohibited_by_law', 'court_order', 'confidential_commercial', 'correction_not_accurate',
  'repetitive_or_unreasonable'] as const;

export interface SubjectRequest {
  id: string;
  reference: string;
  type: RequestType;
  received_at: string;
  due_at: string;
  extended_due_at: string | null;
  effective_due_at: string;
  extension_reason: string;
  commission_notified_at: string | null;
  status: 'open' | 'extended' | 'completed' | 'refused';
  outcome: string;
  refusal_reason: string;
  closed_at: string | null;
  owner: string | null;
  clock: Clock;
  created_at: string;
  updated_at: string;
}

export const privacyApi = {
  listBreaches: async () => (await http.get<Breach[]>('/breaches')).data,
  createBreach: async (b: BreachInput) => (await http.post<Breach>('/breaches', b)).data,
  updateBreach: async (id: string, b: BreachInput) => (await http.patch<Breach>(`/breaches/${id}`, b)).data,
  getDraft: async (id: string) => (await http.get<NotificationDraft>(`/breaches/${id}/notification-draft`)).data,
  approveDraft: async (id: string) =>
    (await http.post<NotificationDraft>(`/breaches/${id}/notification-draft/approve`)).data,
  listRequests: async () => (await http.get<SubjectRequest[]>('/requests')).data,
  createRequest: async (r: { type: RequestType; received_at?: string }) =>
    (await http.post<SubjectRequest>('/requests', r)).data,
  updateRequest: async (id: string, r: Partial<Pick<SubjectRequest, 'status' | 'outcome' | 'refusal_reason'>>) =>
    (await http.patch<SubjectRequest>(`/requests/${id}`, r)).data,
  extendRequest: async (id: string, r: { extension_reason: string; commission_notified_at: string }) =>
    (await http.post<SubjectRequest>(`/requests/${id}/extend`, r)).data,
};
