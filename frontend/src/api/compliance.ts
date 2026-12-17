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
