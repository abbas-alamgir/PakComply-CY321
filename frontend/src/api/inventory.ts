import { http } from './http';

export type LegalBasis =
  | 'consent' | 'contract' | 'pre_contract' | 'legal_obligation' | 'medical_public_health'
  | 'vital_interests' | 'court_order' | 'legitimate_interest' | 'statutory_function';
export const LEGAL_BASES: LegalBasis[] = [
  'consent', 'contract', 'pre_contract', 'legal_obligation', 'medical_public_health',
  'vital_interests', 'court_order', 'legitimate_interest', 'statutory_function',
];
export type DataClass = 'ordinary' | 'sensitive' | 'critical';

export interface DataCategory {
  id: string;
  code: string;
  name: string;
  name_ur: string;
  data_class: DataClass;
  sensitive_type: string;
  concerns_children: boolean;
  active: boolean;
  is_global: boolean;
}

export interface Activity {
  id: string;
  name: string;
  purpose: string;
  legal_basis: LegalBasis | '';
  legal_basis_note: string;
  categories: string[];
  data_stores: string[];
  vendors: string[];
  subject_types: string[];
  retention_period_days: number | null;
  retention_mechanism: string;
  cross_border: boolean;
  destination_countries: string[];
  children_data: boolean;
  age_verification: boolean;
  parental_consent: boolean;
  automated_decisions: boolean;
  explicit_consent_obtained: boolean;
  sensitive_condition: string;
  owner: string | null;
  highest_data_class: DataClass;
  created_at: string;
  updated_at: string;
}
export type ActivityInput = Partial<Omit<Activity, 'id' | 'owner' | 'highest_data_class' | 'created_at' | 'updated_at'>>;

export interface Vendor {
  id: string;
  name: string;
  role: 'processor' | 'third_party' | 'recipient';
  country: string;
  handles_personal_data: boolean;
  contract_evidence: string | null;
  security_review_evidence: string | null;
  last_review_at: string | null;
  listed_in_notice: boolean | null;
  listed_in_notice_source: '' | 'analyzer' | 'manual';
  created_at: string;
  updated_at: string;
}
export type VendorInput = Partial<Pick<Vendor, 'name' | 'role' | 'country' | 'handles_personal_data' | 'listed_in_notice'>>;

export interface Transfer {
  id: string;
  activity: string;
  vendor: string | null;
  destination_country: string;
  data_class: DataClass;
  basis: '' | 'adequacy' | 'explicit_consent' | 'binding_contract' | 'commission_permission';
  evidence: string | null;
  created_at: string;
}

export interface PolicyDocument {
  id: string;
  source: 'upload' | 'url' | 'paste';
  url: string;
  file_ref: string;
  text: string;
  text_hash: string;
  language: string;
  version: number;
  uploaded_at: string;
  uploaded_by: string | null;
  latest_score: number | null;
}

export type ItemStatus = 'present' | 'missing' | 'unclear';
export interface Quote { text: string; start: number; end: number }
export interface PolicyAnalysis {
  id: string;
  policy_document: string;
  analyzer: 'llm' | 'keyword';
  model_name: string;
  score: number;
  created_at: string;
  result_json: {
    items: Record<string, { status: ItemStatus; quotes: Quote[]; reason: string }>;
    notice_items: string[];
    extra_items: string[];
    missing: string[];
    languages: { primary: string; english: boolean; urdu: boolean; other_language: boolean };
    named_vendors: string[];
    unnamed_vendors: string[];
    undisclosed_transfer_countries: string[];
    dropped_quotes: number;
    note: string;
  };
}

export interface ImportError { row: number; errors: Record<string, string[]> }

const multipart = { headers: { 'Content-Type': 'multipart/form-data' } };

export const inventoryApi = {
  listCategories: async () => (await http.get<DataCategory[]>('/data-categories')).data,
  listActivities: async () => (await http.get<Activity[]>('/activities')).data,
  createActivity: async (a: ActivityInput) => (await http.post<Activity>('/activities', a)).data,
  updateActivity: async (id: string, a: ActivityInput) => (await http.patch<Activity>(`/activities/${id}`, a)).data,
  deleteActivity: async (id: string) => {
    await http.delete(`/activities/${id}`);
  },
  importCsv: async (file: File) => {
    const data = new FormData();
    data.append('file', file);
    return (await http.post<{ imported: number }>('/activities/import-csv', data, multipart)).data;
  },
  listVendors: async () => (await http.get<Vendor[]>('/vendors')).data,
  createVendor: async (v: VendorInput) => (await http.post<Vendor>('/vendors', v)).data,
  updateVendor: async (id: string, v: VendorInput) => (await http.patch<Vendor>(`/vendors/${id}`, v)).data,
  listTransfers: async () => (await http.get<Transfer[]>('/transfers')).data,
  createTransfer: async (t: Pick<Transfer, 'activity' | 'destination_country' | 'basis'>) =>
    (await http.post<Transfer>('/transfers', t)).data,
  listPolicies: async () => (await http.get<PolicyDocument[]>('/policies')).data,
  addPolicy: async (p: { source: 'paste' | 'url' | 'upload'; text?: string; url?: string; file?: File }) => {
    if (p.source === 'upload' && p.file) {
      const data = new FormData();
      data.append('source', 'upload');
      data.append('file', p.file);
      return (await http.post<PolicyDocument>('/policies', data, multipart)).data;
    }
    return (await http.post<PolicyDocument>('/policies', p)).data;
  },
  analyze: async (id: string) => (await http.post<PolicyAnalysis>(`/policies/${id}/analyze`)).data,
  getAnalysis: async (id: string) => (await http.get<PolicyAnalysis>(`/policies/${id}/analysis`)).data,
};

/** Same-origin links; the browser sends the session cookie. */
export const CSV_TEMPLATE_URL = '/api/v1/activities/import-csv';
export const ROPA_EXPORT_URL = '/api/v1/ropa/export';
