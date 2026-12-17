import { afterEach, describe, expect, it } from 'vitest';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { http, HttpResponse } from 'msw';
import axe from 'axe-core';
import i18n from '../../i18n/config';
import { server } from '../../mocks/server';
import {
  ApplicableRules,
  Assessment,
  Progress,
  Question,
  QuestionnairePayload,
  Rule,
  Rulebook,
  Scope,
} from '../../api/compliance';
import { Role } from '../../types';
import { OnboardingView } from '../OnboardingView';
import { QuestionnaireView } from '../QuestionnaireView';
import { RulebookView } from '../RulebookView';

const API = '/api/v1';

const renderWith = (ui: React.ReactElement, path = '/') => {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[path]}>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
};

const seriousViolations = async (container: HTMLElement) =>
  (await axe.run(container)).violations.filter((v) => v.impact === 'critical' || v.impact === 'serious');

const csrf = http.get(`${API}/auth/csrf`, () => new HttpResponse(null, { status: 204 }));

afterEach(async () => {
  if (i18n.language !== 'en') await act(() => i18n.changeLanguage('en'));
});

// ---------------------------------------------------------------------------
// Fixtures
// ---------------------------------------------------------------------------

const scope = (overrides: Partial<Scope> = {}): Scope => ({
  pakistan_presence: 'established',
  personal_use_only: false,
  role: 'controller',
  handles_children: false,
  handles_sensitive: false,
  handles_critical: false,
  sends_data_abroad: false,
  uses_automated_decisions: false,
  processes_biometric_data: false,
  significant_flag: false,
  approx_data_subjects: '',
  in_scope: true,
  onboarded_at: null,
  ...overrides,
});

const applicable: ApplicableRules = {
  framework_version: '2023-draft.1',
  in_scope: true,
  out_of_scope_reason: '',
  onboarded: true,
  total_rules: 67,
  applicable_count: 41,
  by_area: [
    { area: 'security', label: 'Security Safeguards', count: 9 },
    { area: 'breach', label: 'Breach Management', count: 3 },
  ],
  rules: [],
};

const ruleSummary = { id: 'R-9.2c', ref: 's.9(2)(c)', title: 'Access control', area: 'security', applies_to: 'both' as const, penalty_tier: 'T2', commission_defined: false, verified: false };

const question = (overrides: Partial<Question> = {}): Question => ({
  code: 'Q-SEC-01',
  group: 'security',
  order: 1,
  text_en: 'Is multi-factor authentication enforced for all staff accounts?',
  text_ur: 'کیا تمام عملے کے اکاؤنٹس کے لیے ملٹی فیکٹر تصدیق لازمی ہے؟',
  help_text_en: '',
  help_text_ur: '',
  answer_type: 'yes_no_partial_na',
  choices: [],
  evidence_required: true,
  auto_check_test_code: 'T-IDP-MFA-ALL',
  requirements: [ruleSummary],
  answer: null,
  ...overrides,
});

const breachQuestion = question({
  code: 'Q-BRE-01',
  group: 'breach',
  text_en: 'Do you have an approved breach response procedure?',
  text_ur: 'کیا آپ کے پاس خلاف ورزی سے نمٹنے کا منظور شدہ طریقہ کار ہے؟',
  evidence_required: false,
  requirements: [{ ...ruleSummary, id: 'R-13.1', ref: 's.13(1)', area: 'breach' }],
});

const progress = (answered: number): Progress => ({
  total: 2,
  answered,
  percent: Math.round((100 * answered) / 2),
  groups: [
    { group: 'security', label: 'Security', total: 1, answered: Math.min(answered, 1), percent: answered ? 100 : 0 },
    { group: 'breach', label: 'Breach', total: 1, answered: 0, percent: 0 },
  ],
});

const payload = (questions: Question[] = [question(), breachQuestion], answered = 0): QuestionnairePayload => ({
  progress: progress(answered),
  groups: [
    { group: 'security', label: 'Security', questions: questions.filter((q) => q.group === 'security') },
    { group: 'breach', label: 'Breach', questions: questions.filter((q) => q.group === 'breach') },
  ],
});

const assessment = (overrides: Partial<Assessment> = {}): Assessment => ({
  id: '0b6a1f6e-0000-4000-8000-000000000001',
  framework_version: '2023-draft.1',
  status: 'in_progress',
  started_at: '2026-12-01T09:00:00Z',
  completed_at: null,
  readiness_pct: null,
  weighted_score: null,
  scope_snapshot_json: {},
  created_by_name: 'Ayesha Khan',
  ...overrides,
});

const rule = (overrides: Partial<Rule> = {}): Rule => ({
  ...ruleSummary,
  section: 's.9',
  plain_text: 'Control who can access personal data.',
  condition_expr: '',
  check_types: ['config', 'questionnaire'],
  deadline_spec: '',
  penalty_amount_usd: 50000,
  order: 1,
  verified_by: '',
  verified_at: null,
  legal_review_note: '',
  applicable: true,
  question_codes: ['Q-SEC-01'],
  control_codes: ['C-ACCESS'],
  ...overrides,
});

const rules: Rule[] = [
  rule(),
  rule({
    id: 'R-14.1',
    ref: 's.14(1)',
    title: "Parental consent for children's data",
    plain_text: 'Get consent from a parent or guardian before processing data about a child.',
    area: 'children',
    applies_to: 'controller',
    condition_expr: 'handles_children',
    penalty_tier: 'T3',
    applicable: false,
    verified: true,
    verified_by: 'Legal reviewer',
  }),
];

const rulebook: Rulebook = {
  code: 'PDPB-2023',
  name: 'Personal Data Protection Bill, 2023 (draft)',
  name_ur: 'ذاتی ڈیٹا کے تحفظ کا بل، 2023 (مسودہ)',
  version: '2023-draft.1',
  status: 'draft',
  effective_date: null,
  loaded_at: '2026-12-01T00:00:00Z',
  rule_count: 2,
  verified_count: 1,
  definitions: [
    {
      term: 'personal_data',
      section: 's.2(z)',
      term_en: 'Personal data',
      term_ur: 'ذاتی ڈیٹا',
      text_en: 'Any information that relates to an identifiable person.',
      text_ur: 'کسی قابل شناخت شخص سے متعلق کوئی بھی معلومات۔',
    },
  ],
  drafting_notes: [
    { section: 's.17(1)', text_en: 's.17(1) refers to s.31(2); this is probably an error.', text_ur: 'غالباً غلطی ہے۔' },
  ],
};

// ---------------------------------------------------------------------------
// Onboarding
// ---------------------------------------------------------------------------

describe('OnboardingView', () => {
  const choose = (group: RegExp, option: RegExp) =>
    fireEvent.click(within(screen.getByRole('group', { name: group })).getByRole('radio', { name: option }));

  it('saves the scoping answers and shows the rules that apply', async () => {
    let body: Record<string, unknown> | undefined;
    let current = scope();
    server.use(
      csrf,
      http.get(`${API}/org/scope`, () => HttpResponse.json(current)),
      http.put(`${API}/org/scope`, async ({ request }) => {
        body = (await request.json()) as Record<string, unknown>;
        current = { ...current, ...body, onboarded_at: '2026-12-17T10:00:00Z' } as Scope;
        return HttpResponse.json(current);
      }),
      http.get(`${API}/org/applicable-rules`, () => HttpResponse.json(applicable)),
    );
    renderWith(<OnboardingView currentRole="admin" />);

    await screen.findByRole('heading', { name: /scope your organisation/i });
    choose(/how do you use personal data/i, /^processor/i);
    choose(/people under 18/i, /^no$/i);
    choose(/roughly how many/i, /1,000 to 10,000/i);
    fireEvent.click(screen.getByRole('button', { name: /save scope/i }));

    expect(await screen.findByText(/41 of 67 rules apply/i)).toBeInTheDocument();
    expect(body).toMatchObject({ role: 'processor', handles_children: false, approx_data_subjects: '1k-10k' });
    expect(screen.getByRole('link', { name: /go to the questionnaire/i })).toHaveAttribute('href', '/questionnaire');
  });

  it('asks for every answer before saving', async () => {
    server.use(http.get(`${API}/org/scope`, () => HttpResponse.json(scope())));
    renderWith(<OnboardingView currentRole="dpo" />);
    await screen.findByRole('heading', { name: /scope your organisation/i });
    fireEvent.click(screen.getByRole('button', { name: /save scope/i }));
    expect(await screen.findByText(/choose an answer/i)).toBeInTheDocument();
  });

  it('explains when the Bill does not apply', async () => {
    server.use(
      http.get(`${API}/org/scope`, () =>
        HttpResponse.json(scope({ personal_use_only: true, in_scope: false, onboarded_at: '2026-12-01T00:00:00Z' })),
      ),
      http.get(`${API}/org/applicable-rules`, () =>
        HttpResponse.json({ ...applicable, in_scope: false, out_of_scope_reason: 'personal_use_only' }),
      ),
    );
    renderWith(<OnboardingView currentRole="admin" />);
    expect(await screen.findByText(/does not apply to purely personal or household use/i)).toBeInTheDocument();
  });

  it.each<Role>(['engineer', 'auditor'])('is read-only for the %s role', async (role) => {
    server.use(
      http.get(`${API}/org/scope`, () => HttpResponse.json(scope({ onboarded_at: '2026-12-01T00:00:00Z' }))),
      http.get(`${API}/org/applicable-rules`, () => HttpResponse.json(applicable)),
    );
    renderWith(<OnboardingView currentRole={role} />);
    await screen.findByText(/only an administrator or dpo can change/i);
    expect(screen.queryByRole('button', { name: /save scope/i })).not.toBeInTheDocument();
    screen.getAllByRole('radio').forEach((r) => expect(r).toBeDisabled());
  });

  it('has no serious accessibility violations', async () => {
    server.use(
      http.get(`${API}/org/scope`, () => HttpResponse.json(scope({ onboarded_at: '2026-12-01T00:00:00Z' }))),
      http.get(`${API}/org/applicable-rules`, () => HttpResponse.json(applicable)),
    );
    const { container } = renderWith(<OnboardingView currentRole="admin" />);
    await screen.findByText(/41 of 67 rules apply/i);
    expect(await seriousViolations(container)).toEqual([]);
  });
});

// ---------------------------------------------------------------------------
// Questionnaire
// ---------------------------------------------------------------------------

describe('QuestionnaireView', () => {
  const withAssessment = (a = assessment(), data = payload()) => [
    http.get(`${API}/assessments`, () => HttpResponse.json([a])),
    http.get(`${API}/assessments/${a.id}/questions`, () => HttpResponse.json(data)),
  ];

  it('starts an assessment and shows the questions by group', async () => {
    let started = false;
    server.use(
      csrf,
      http.get(`${API}/assessments`, () => HttpResponse.json(started ? [assessment()] : [])),
      http.post(`${API}/assessments`, () => {
        started = true;
        return HttpResponse.json(assessment(), { status: 201 });
      }),
      http.get(`${API}/assessments/${assessment().id}/questions`, () => HttpResponse.json(payload())),
    );
    renderWith(<QuestionnaireView currentRole="admin" />);

    fireEvent.click(await screen.findByRole('button', { name: /start assessment/i }));
    expect(await screen.findByText(/multi-factor authentication enforced/i)).toBeInTheDocument();
    expect(screen.getByText(/0 of 2 questions answered/i)).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: /security/i })).toHaveAttribute('aria-selected', 'true');

    fireEvent.mouseDown(screen.getByRole('tab', { name: /breach/i }));
    expect(await screen.findByText(/approved breach response procedure/i)).toBeInTheDocument();
  });

  it('sends people to the scoping questions when onboarding is missing', async () => {
    server.use(
      csrf,
      http.get(`${API}/assessments`, () => HttpResponse.json([])),
      http.post(`${API}/assessments`, () =>
        HttpResponse.json(
          { error: { code: 'onboarding_required', message: 'Answer the scoping questions before starting an assessment.', fields: {} } },
          { status: 400 },
        ),
      ),
    );
    renderWith(<QuestionnaireView currentRole="dpo" />);
    fireEvent.click(await screen.findByRole('button', { name: /start assessment/i }));
    expect(await screen.findByText(/answer the scoping questions before/i)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /answer the scoping questions/i })).toHaveAttribute('href', '/onboarding');
  });

  it('saves an answer as soon as it is chosen and shows its result', async () => {
    let body: unknown;
    const a = assessment();
    server.use(
      csrf,
      ...withAssessment(a),
      http.put(`${API}/assessments/${a.id}/answers/Q-SEC-01`, async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({
          progress: progress(1),
          question: question({
            answer: { value: 'yes', comment: '', answered_at: '2026-12-17T10:00:00Z', answered_by_name: 'Ayesha', result_status: 'needs_evidence' },
          }),
        });
      }),
    );
    renderWith(<QuestionnaireView currentRole="admin" />);

    const group = await screen.findByRole('group', { name: /multi-factor authentication/i });
    fireEvent.click(within(group).getByRole('radio', { name: /^yes$/i }));

    expect(await screen.findByLabelText(/^needs evidence$/i)).toBeInTheDocument();
    expect(body).toEqual({ value: 'yes', comment: '' });
    expect(screen.getByText(/1 of 2 questions answered/i)).toBeInTheDocument();
    expect(within(group).getByRole('radio', { name: /^yes$/i })).toBeChecked();
  });

  it('asks for a reason before saving "not applicable"', async () => {
    const bodies: unknown[] = [];
    const a = assessment();
    server.use(
      csrf,
      ...withAssessment(a),
      http.put(`${API}/assessments/${a.id}/answers/Q-SEC-01`, async ({ request }) => {
        const body = (await request.json()) as { value: string; comment: string };
        bodies.push(body);
        return HttpResponse.json({
          progress: progress(1),
          question: question({
            answer: { ...body, answered_at: '2026-12-17T10:00:00Z', answered_by_name: 'Ayesha', result_status: 'not_applicable' },
          }),
        });
      }),
    );
    renderWith(<QuestionnaireView currentRole="admin" />);

    const group = await screen.findByRole('group', { name: /multi-factor authentication/i });
    fireEvent.click(within(group).getByRole('radio', { name: /not applicable/i }));
    expect(await within(group).findByText(/explain why this question does not apply/i)).toBeInTheDocument();
    expect(bodies).toEqual([]);

    const comment = within(group).getByLabelText(/comment/i);
    fireEvent.change(comment, { target: { value: 'We have no staff accounts.' } });
    fireEvent.blur(comment);

    expect(await screen.findByLabelText(/^not applicable$/i)).toBeInTheDocument();
    expect(bodies).toEqual([{ value: 'na', comment: 'We have no staff accounts.' }]);
  });

  it('shows the server error when an answer is refused', async () => {
    const a = assessment();
    server.use(
      csrf,
      ...withAssessment(a),
      http.put(`${API}/assessments/${a.id}/answers/Q-SEC-01`, () =>
        HttpResponse.json(
          { error: { code: 'assessment_completed', message: 'This assessment is completed and can no longer change.', fields: {} } },
          { status: 409 },
        ),
      ),
    );
    renderWith(<QuestionnaireView currentRole="admin" />);
    const group = await screen.findByRole('group', { name: /multi-factor authentication/i });
    fireEvent.click(within(group).getByRole('radio', { name: /^no$/i }));
    expect(await screen.findByText(/can no longer change/i)).toBeInTheDocument();
    expect(within(group).getByRole('radio', { name: /^no$/i })).not.toBeChecked();
  });

  it('completes the assessment after confirmation', async () => {
    let completed = false;
    const a = assessment();
    server.use(
      csrf,
      http.get(`${API}/assessments`, () =>
        HttpResponse.json([completed ? assessment({ status: 'completed', completed_at: '2026-12-17T11:00:00Z' }) : a]),
      ),
      http.get(`${API}/assessments/${a.id}/questions`, () => HttpResponse.json(payload())),
      http.post(`${API}/assessments/${a.id}/complete`, () => {
        completed = true;
        return HttpResponse.json(assessment({ status: 'completed' }));
      }),
    );
    renderWith(<QuestionnaireView currentRole="admin" />);
    fireEvent.click(await screen.findByRole('button', { name: /complete assessment/i }));
    fireEvent.click(screen.getByRole('button', { name: /complete and freeze answers/i }));
    expect(await screen.findByText(/this assessment is frozen/i)).toBeInTheDocument();
    screen.getAllByRole('radio').forEach((r) => expect(r).toBeDisabled());
  });

  it.each<Role>(['engineer', 'auditor'])('is read-only for the %s role', async (role) => {
    server.use(...withAssessment());
    renderWith(<QuestionnaireView currentRole={role} />);
    await screen.findByText(/only an administrator or dpo can answer/i);
    await screen.findByText(/multi-factor authentication enforced/i);
    screen.getAllByRole('radio').forEach((r) => expect(r).toBeDisabled());
    expect(screen.queryByRole('button', { name: /complete assessment/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /start assessment/i })).not.toBeInTheDocument();
  });

  it('tells employees the questionnaire is not for their role', async () => {
    server.use(
      http.get(`${API}/assessments`, () =>
        HttpResponse.json({ error: { code: 'permission_denied', message: 'Forbidden', fields: {} } }, { status: 403 }),
      ),
    );
    renderWith(<QuestionnaireView currentRole="employee" />);
    expect(await screen.findByText(/your role cannot view the questionnaire/i)).toBeInTheDocument();
  });

  it('shows the questions in Urdu, right to left', async () => {
    server.use(...withAssessment());
    await act(() => i18n.changeLanguage('ur'));
    renderWith(<QuestionnaireView currentRole="admin" />);
    expect(await screen.findByText(/ملٹی فیکٹر تصدیق/)).toBeInTheDocument();
    expect(screen.getByRole('heading', { level: 1, name: 'تعمیل کا سوالنامہ' })).toBeInTheDocument();
    expect(document.documentElement).toHaveAttribute('dir', 'rtl');
  });

  it('has no serious accessibility violations', async () => {
    const answered = question({
      answer: { value: 'no', comment: 'Rolling out next month.', answered_at: '2026-12-17T10:00:00Z', answered_by_name: 'Ayesha', result_status: 'fail' },
    });
    server.use(...withAssessment(assessment(), payload([answered, breachQuestion], 1)));
    const { container } = renderWith(<QuestionnaireView currentRole="admin" />);
    await screen.findByText(/multi-factor authentication enforced/i);
    expect(await seriousViolations(container)).toEqual([]);
  });
});

// ---------------------------------------------------------------------------
// Rulebook
// ---------------------------------------------------------------------------

describe('RulebookView', () => {
  const rulebookHandlers = [
    http.get(`${API}/rulebook`, () => HttpResponse.json(rulebook)),
    http.get(`${API}/rules`, () => HttpResponse.json(rules)),
  ];

  it('lists the rules with their verification status', async () => {
    server.use(...rulebookHandlers);
    renderWith(<RulebookView />);
    expect(await screen.findByText('Access control')).toBeInTheDocument();
    expect(screen.getByText(/parental consent/i)).toBeInTheDocument();
    expect(screen.getByText(/1 of 2 rules have been checked against the bill text/i)).toBeInTheDocument();

    const rows = screen.getAllByRole('row');
    expect(within(rows[1]).getByText('Unverified')).toBeInTheDocument();
    expect(within(rows[1]).getByText(/applies to you/i)).toBeInTheDocument();
    expect(within(rows[2]).queryByText('Unverified')).not.toBeInTheDocument();
  });

  it('filters to the rules that apply, by area and by search', async () => {
    server.use(...rulebookHandlers);
    renderWith(<RulebookView />);
    await screen.findByText('Access control');

    fireEvent.click(screen.getByRole('checkbox', { name: /only rules that apply to us/i }));
    expect(screen.queryByText(/parental consent/i)).not.toBeInTheDocument();
    expect(screen.getByText(/1 rules shown/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('checkbox', { name: /only rules that apply to us/i }));
    fireEvent.change(screen.getByRole('combobox', { name: /filter by area/i }), { target: { value: 'children' } });
    expect(screen.queryByText('Access control')).not.toBeInTheDocument();
    expect(screen.getByText(/parental consent/i)).toBeInTheDocument();

    fireEvent.change(screen.getByRole('searchbox', { name: /search rules/i }), { target: { value: 'nothing like this' } });
    expect(screen.getByText(/no rules match/i)).toBeInTheDocument();
  });

  it('opens a rule from a link and shows its details', async () => {
    server.use(...rulebookHandlers);
    renderWith(<RulebookView />, '/rulebook?rule=R-14.1');
    const drawer = await screen.findByRole('dialog');
    expect(within(drawer).getByText('handles_children')).toBeInTheDocument();
    expect(within(drawer).getByText(/checked against the bill by legal reviewer/i)).toBeInTheDocument();
  });

  it('opens a rule from its row', async () => {
    server.use(...rulebookHandlers);
    renderWith(<RulebookView />);
    fireEvent.click(await screen.findByRole('button', { name: /details for r-9.2c/i }));
    const drawer = await screen.findByRole('dialog');
    expect(within(drawer).getByText(/not yet checked against the bill text/i)).toBeInTheDocument();
    expect(within(drawer).getByText(/up to \$50,000/i)).toBeInTheDocument();
  });

  it('shows definitions and drafting notes', async () => {
    server.use(...rulebookHandlers);
    renderWith(<RulebookView />);
    await screen.findByText('Access control');

    fireEvent.mouseDown(screen.getByRole('tab', { name: /definitions/i }));
    expect(await screen.findByText('Personal data')).toBeInTheDocument();

    fireEvent.mouseDown(screen.getByRole('tab', { name: /drafting notes/i }));
    expect(await screen.findByText(/probably an error/i)).toBeInTheDocument();
  });

  it('has no serious accessibility violations', async () => {
    server.use(...rulebookHandlers);
    const { container } = renderWith(<RulebookView />);
    await screen.findByText('Access control');
    await waitFor(() => expect(screen.getByText(/1 of 2 rules/i)).toBeInTheDocument());
    expect(await seriousViolations(container)).toEqual([]);
  });
});

describe('QuestionnaireView evidence', () => {
  it('attaches evidence to an answer that needs it', async () => {
    const a = assessment();
    let body = '';
    let answered = question({
      answer: { value: 'yes', comment: '', answered_at: '2026-12-17T10:00:00Z', answered_by_name: 'Ayesha', result_status: 'needs_evidence' },
    });
    server.use(
      csrf,
      http.get(`${API}/assessments`, () => HttpResponse.json([a])),
      http.get(`${API}/assessments/${a.id}/questions`, () => HttpResponse.json(payload([answered, breachQuestion], 1))),
      http.post(`${API}/evidence`, async ({ request }) => {
        body = await request.text();
        answered = question({ answer: { ...answered.answer!, result_status: 'pass' } });
        return HttpResponse.json({ id: 'e1' }, { status: 201 });
      }),
    );
    renderWith(<QuestionnaireView currentRole="admin" />);
    const input = await screen.findByLabelText(/attach evidence to turn/i);
    fireEvent.change(input, { target: { files: [new File(['%PDF-1.4'], 'mfa.pdf')] } });
    expect(await screen.findByLabelText(/^pass$/i)).toBeInTheDocument();
    expect(body).toMatch(/name="question_code"\r\n\r\nQ-SEC-01/);
    expect(body).toContain(a.id);
  });
});
