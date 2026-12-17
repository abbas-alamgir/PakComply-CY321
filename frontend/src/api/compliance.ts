import { http } from './http';

export type PakistanPresence = 'established' | 'foreign_targeting' | 'none';
export type OrgRole = 'controller' | 'processor' | 'both';
export type DataSubjects = '<1k' | '1k-10k' | '10k-100k' | '>100k';

export interface Scope {
  pakistan_presence: PakistanPresence;
  personal_use_only: boolean;
  role: OrgRole;
  handles_children: boolean;
  handles_sensitive: boolean;
  handles_critical: boolean;
  sends_data_abroad: boolean;
  uses_automated_decisions: boolean;
  processes_biometric_data: boolean;
  significant_flag: boolean;
  approx_data_subjects: DataSubjects | '';
  in_scope: boolean;
  onboarded_at: string | null;
}

export type ScopeInput = Omit<Scope, 'in_scope' | 'onboarded_at'>;

export interface RuleSummary {
  id: string;
  ref: string;
  title: string;
  area: string;
  applies_to: OrgRole;
  penalty_tier: string;
  commission_defined: boolean;
  verified: boolean;
}

export interface ApplicableRules {
  framework_version: string;
  in_scope: boolean;
  out_of_scope_reason: '' | 'personal_use_only' | 'no_pakistan_link';
  onboarded: boolean;
  total_rules: number;
  applicable_count: number;
  by_area: { area: string; label: string; count: number }[];
  rules: RuleSummary[];
}

export interface Rule extends RuleSummary {
  section: string;
  plain_text: string;
  condition_expr: string;
  check_types: string[];
  deadline_spec: string;
  penalty_amount_usd: number | null;
  order: number;
  verified_by: string;
  verified_at: string | null;
  legal_review_note: string;
  applicable: boolean | null;
  question_codes: string[];
  control_codes: string[];
}

export interface Definition {
  term: string;
  section: string;
  term_en: string;
  term_ur: string;
  text_en: string;
  text_ur: string;
}

export interface DraftingNote {
  section: string;
  text_en: string;
  text_ur: string;
}

export interface Rulebook {
  code: string;
  name: string;
  name_ur: string;
  version: string;
  status: string;
  effective_date: string | null;
  loaded_at: string | null;
  rule_count: number;
  verified_count: number;
  definitions: Definition[];
  drafting_notes: DraftingNote[];
}

export type AssessmentStatus = 'in_progress' | 'completed';

export interface Assessment {
  id: string;
  framework_version: string;
  status: AssessmentStatus;
  started_at: string;
  completed_at: string | null;
  readiness_pct: string | null;
  weighted_score: string | null;
  scope_snapshot_json: Record<string, unknown>;
  created_by_name: string;
}

export interface GroupProgress {
  group: string;
  label: string;
  total: number;
  answered: number;
  percent: number;
}

export interface Progress {
  total: number;
  answered: number;
  percent: number;
  groups: GroupProgress[];
}

export type YesNoValue = 'yes' | 'no' | 'partial' | 'na';
export type ResultStatus = 'pass' | 'fail' | 'partial' | 'needs_evidence' | 'not_applicable' | 'pending_commission' | '';

export interface SavedAnswer {
  value: string;
  comment: string;
  answered_at: string;
  answered_by_name: string;
  result_status: ResultStatus;
}

export interface Question {
  code: string;
  group: string;
  order: number;
  text_en: string;
  text_ur: string;
  help_text_en: string;
  help_text_ur: string;
  answer_type: 'yes_no_partial_na' | 'text' | 'number' | 'choice';
  choices: string[];
  evidence_required: boolean;
  auto_check_test_code: string;
  requirements: RuleSummary[];
  answer: SavedAnswer | null;
}

export interface QuestionGroup {
  group: string;
  label: string;
  questions: Question[];
}

export interface QuestionnairePayload {
  progress: Progress;
  groups: QuestionGroup[];
}

export interface AnswerPayload {
  progress: Progress;
  question: Question;
}

export const complianceApi = {
  getScope: async () => (await http.get<Scope>('/org/scope')).data,
  saveScope: async (scope: ScopeInput) => (await http.put<Scope>('/org/scope', scope)).data,
  getApplicableRules: async () => (await http.get<ApplicableRules>('/org/applicable-rules')).data,
  getRulebook: async () => (await http.get<Rulebook>('/rulebook')).data,
  getRules: async (params: { area?: string; applicable?: boolean } = {}) =>
    (
      await http.get<Rule[]>('/rules', {
        params: {
          ...(params.area ? { area: params.area } : {}),
          ...(params.applicable ? { applicable: 'true' } : {}),
        },
      })
    ).data,
  listAssessments: async () => (await http.get<Assessment[]>('/assessments')).data,
  startAssessment: async () => (await http.post<Assessment>('/assessments')).data,
  completeAssessment: async (id: string) => (await http.post<Assessment>(`/assessments/${id}/complete`)).data,
  getQuestions: async (id: string) => (await http.get<QuestionnairePayload>(`/assessments/${id}/questions`)).data,
  saveAnswer: async (id: string, code: string, value: string, comment: string) =>
    (await http.put<AnswerPayload>(`/assessments/${id}/answers/${encodeURIComponent(code)}`, { value, comment }))
      .data,
};

// ---------------------------------------------------------------------------
// Phase 2: findings, checklist, tasks, exceptions, evidence, documents
// ---------------------------------------------------------------------------

export type FindingStatus = 'pass' | 'partial' | 'needs_evidence' | 'fail' | 'pending_commission';
export type RiskBand = 'low' | 'medium' | 'high' | 'critical';

export interface Recommendation {
  text: string;
  bill_reference: string;
  priority: 'p1' | 'p2' | 'p3';
  effort: 'low' | 'medium' | 'high';
  suggested_due_days: number;
}

export interface Finding {
  id: string;
  requirement_id: string;
  ref: string;
  title: string;
  area: string;
  penalty_tier: string;
  status: FindingStatus;
  impact: number;
  likelihood: number;
  exposure: string;
  risk_score: string;
  risk_band: RiskBand;
  rationale: string;
  mismatch: boolean;
  evaluated_at: string;
  recommendation: Recommendation | null;
}

export interface EvaluationSummary {
  findings: number;
  failing: number;
  mismatches: number;
  tasks_created: number;
  readiness_pct: string | null;
  weighted_score: string | null;
}

export interface ChecklistControl {
  code: string;
  name: string;
  type: string;
  status: FindingStatus | 'not_applicable';
  requirement_ids: string[];
  open_tasks: number;
  due_at: string | null;
  owner_name: string;
  evidence_count: number;
  document_count: number;
}

export interface Checklist {
  assessment_id: string | null;
  evaluated: boolean;
  groups: { area: string; controls: ChecklistControl[] }[];
}

export type TaskStatus = 'open' | 'in_progress' | 'done' | 'accepted_risk';

export interface Task {
  id: string;
  source_type: string;
  source_id: string;
  title: string;
  description: string;
  assignee: string | null;
  assignee_name: string;
  due_at: string | null;
  status: TaskStatus;
  priority: 'high' | 'medium' | 'low';
  external_ticket_ref: string;
  exception: string | null;
  created_at: string;
  updated_at: string;
}

export interface EvidenceRecord {
  id: string;
  title: string;
  file_name: string;
  file_size: number;
  mime_type: string;
  hash: string;
  captured_at: string;
  retention_until: string | null;
  source: 'auto' | 'upload';
  control_code: string;
  requirement: string | null;
  assessment: string | null;
  task: string | null;
  uploaded_by_name: string;
}

export interface EvidenceUpload {
  file: File;
  title?: string;
  control_code?: string;
  requirement_id?: string;
  assessment_id?: string;
  question_code?: string;
  task_id?: string;
}

export interface DocumentRecord {
  id: string;
  type: 'policy' | 'notice' | 'contract' | 'training' | 'procedure' | 'report';
  title: string;
  version: string;
  status: 'draft' | 'approved' | 'retired';
  control_codes: string[];
  approved_by: string | null;
  approved_at: string | null;
  file_name: string;
  hash: string;
  requires_acceptance: boolean;
  accepted_by_me: boolean;
  acceptance_count: number;
  created_at: string;
  updated_at: string;
}

const form = (fields: Record<string, string | Blob | boolean | undefined>) => {
  const data = new FormData();
  Object.entries(fields).forEach(([k, v]) => {
    if (v !== undefined && v !== '') data.append(k, typeof v === 'boolean' ? String(v) : v);
  });
  return data;
};
const multipart = { headers: { 'Content-Type': 'multipart/form-data' } };

export const resultsApi = {
  evaluate: async (id: string) => (await http.post<EvaluationSummary>(`/assessments/${id}/evaluate`)).data,
  getFindings: async (id: string) => (await http.get<Finding[]>(`/assessments/${id}/findings`)).data,
  getChecklist: async () => (await http.get<Checklist>('/checklist')).data,
  listTasks: async () => (await http.get<Task[]>('/tasks')).data,
  updateTask: async (id: string, patch: Partial<Pick<Task, 'status' | 'assignee' | 'due_at'>>) =>
    (await http.patch<Task>(`/tasks/${id}`, patch)).data,
  listEvidence: async () => (await http.get<EvidenceRecord[]>('/evidence')).data,
  uploadEvidence: async ({ file, ...rest }: EvidenceUpload) =>
    (await http.post<EvidenceRecord>('/evidence', form({ file, ...rest }), multipart)).data,
  /** A signed link that works for 5 minutes. */
  evidenceLink: async (id: string) => (await http.get<{ url: string }>(`/evidence/${id}/download`)).data.url,
  listDocuments: async () => (await http.get<DocumentRecord[]>('/documents')).data,
  createDocument: async (doc: { type: string; title: string; version: string; requires_acceptance: boolean; file?: File }) =>
    (await http.post<DocumentRecord>('/documents', form(doc), multipart)).data,
  approveDocument: async (id: string) => (await http.post<DocumentRecord>(`/documents/${id}/approve`)).data,
  acceptDocument: async (id: string) => (await http.post<DocumentRecord>(`/documents/${id}/accept`)).data,
};
