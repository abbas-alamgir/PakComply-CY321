import { describe, expect, it } from 'vitest';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { http, HttpResponse } from 'msw';
import axe from 'axe-core';
import { server } from '../../mocks/server';
import { Assessment, Checklist, DocumentRecord, EvidenceRecord, Finding, Task } from '../../api/compliance';
import { GapsView } from '../GapsView';
import { EvidenceView } from '../EvidenceView';
import { ChecklistView } from '../ChecklistView';

const API = '/api/v1';
const csrf = http.get(`${API}/auth/csrf`, () => new HttpResponse(null, { status: 204 }));

const renderWith = (ui: React.ReactElement) => {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
};

const seriousViolations = async (container: HTMLElement) =>
  (await axe.run(container)).violations.filter((v) => v.impact === 'critical' || v.impact === 'serious');

const assessment: Assessment = {
  id: 'a1',
  framework_version: '2023-draft.1',
  status: 'in_progress',
  started_at: '2026-12-01T09:00:00Z',
  completed_at: null,
  readiness_pct: '40.00',
  weighted_score: '62.50',
  scope_snapshot_json: {},
  created_by_name: 'Ayesha Khan',
};

const finding = (o: Partial<Finding> = {}): Finding => ({
  id: 'f1',
  requirement_id: 'R-9.2c',
  ref: 's.9(2)(c)',
  title: 'Access control',
  area: 'security',
  penalty_tier: 'T2',
  status: 'fail',
  impact: 5,
  likelihood: 3,
  exposure: '1.0',
  risk_score: '15.0',
  risk_band: 'critical',
  rationale: '',
  mismatch: true,
  evaluated_at: '2026-12-17T10:00:00Z',
  recommendation: {
    text: 'Enforce multi-factor authentication for all accounts.',
    bill_reference: 's.9(2)(c)',
    priority: 'p1',
    effort: 'low',
    suggested_due_days: 14,
  },
  ...o,
});

const task = (o: Partial<Task> = {}): Task => ({
  id: 't1',
  source_type: 'finding',
  source_id: 'R-9.2c',
  title: 'R-9.2c: Access control',
  description: '',
  assignee: 'u-emp',
  assignee_name: 'Bilal',
  due_at: '2026-12-31T00:00:00Z',
  status: 'open',
  priority: 'high',
  external_ticket_ref: '',
  exception: null,
  created_at: '',
  updated_at: '',
  ...o,
});

const findingsHandlers = (findings: Finding[] = [finding(), finding({ id: 'f2', requirement_id: 'R-13.1', title: 'Breach notification', status: 'partial', risk_score: '6.0', risk_band: 'medium', mismatch: false, recommendation: null })]) => [
  http.get(`${API}/assessments`, () => HttpResponse.json([assessment])),
  http.get(`${API}/assessments/a1/findings`, () => HttpResponse.json(findings)),
  http.get(`${API}/tasks`, () => HttpResponse.json([task()])),
];

describe('GapsView (findings)', () => {
  it('shows ranked findings with risk bands, recommendations and scores', async () => {
    server.use(...findingsHandlers());
    renderWith(<GapsView currentRole="admin" currentUserId="u1" />);
    expect(await screen.findByText('Access control')).toBeInTheDocument();
    expect(screen.getByText('Critical')).toBeInTheDocument();
    expect(screen.getByText(/enforce multi-factor/i)).toBeInTheDocument();
    expect(screen.getByText(/P1 · fix within 14 days/)).toBeInTheDocument();
    expect(screen.getByText(/answer contradicts a check/i)).toBeInTheDocument();
    expect(screen.getByText('40%')).toBeInTheDocument();
    expect(screen.getByText('63%')).toBeInTheDocument();
  });

  it('evaluates the assessment and reports the result', async () => {
    let evaluated = false;
    server.use(
      csrf,
      ...findingsHandlers(),
      http.post(`${API}/assessments/a1/evaluate`, () => {
        evaluated = true;
        return HttpResponse.json({ findings: 41, failing: 7, mismatches: 1, tasks_created: 7, readiness_pct: '40.00', weighted_score: '62.50' });
      }),
    );
    renderWith(<GapsView currentRole="dpo" currentUserId="u1" />);
    fireEvent.click(await screen.findByRole('button', { name: /evaluate now/i }));
    expect(await screen.findByText(/41 rules checked: 7 failing, 7 new tasks/i)).toBeInTheDocument();
    expect(evaluated).toBe(true);
  });

  it.each(['engineer', 'auditor'] as const)('does not offer evaluation to the %s role', async (role) => {
    server.use(...findingsHandlers());
    renderWith(<GapsView currentRole={role} currentUserId="u1" />);
    await screen.findByText('Access control');
    expect(screen.queryByRole('button', { name: /evaluate now/i })).not.toBeInTheDocument();
  });

  it('lets employees move only their own tasks, without loading findings', async () => {
    let findingsRequested = false;
    let patched: unknown;
    server.use(
      csrf,
      http.get(`${API}/assessments`, () => {
        findingsRequested = true;
        return HttpResponse.json([]);
      }),
      http.get(`${API}/tasks`, () => HttpResponse.json([task()])),
      http.patch(`${API}/tasks/t1`, async ({ request }) => {
        patched = await request.json();
        return HttpResponse.json(task({ status: 'done' }));
      }),
    );
    renderWith(<GapsView currentRole="employee" currentUserId="u-emp" />);
    expect(await screen.findByRole('heading', { name: /my tasks/i })).toBeInTheDocument();
    fireEvent.change(await screen.findByRole('combobox', { name: /status of r-9.2c/i }), { target: { value: 'done' } });
    await waitFor(() => expect(patched).toEqual({ status: 'done' }));
    expect(findingsRequested).toBe(false);
  });

  it('has no serious accessibility violations', async () => {
    server.use(...findingsHandlers());
    const { container } = renderWith(<GapsView currentRole="admin" currentUserId="u1" />);
    await screen.findByText('Access control');
    await screen.findByText('Bilal');
    expect(await seriousViolations(container)).toEqual([]);
  });
});

// ---------------------------------------------------------------------------

const evidence: EvidenceRecord = {
  id: 'e1',
  title: 'MFA policy screenshot',
  file_name: 'mfa.pdf',
  file_size: 20480,
  mime_type: 'application/pdf',
  hash: 'a'.repeat(64),
  captured_at: '2026-12-17T10:00:00Z',
  retention_until: '2029-12-17T10:00:00Z',
  source: 'upload',
  control_code: 'C-SEC-MFA',
  requirement: null,
  assessment: null,
  task: null,
  uploaded_by_name: 'Ayesha Khan',
};

const doc = (o: Partial<DocumentRecord> = {}): DocumentRecord => ({
  id: 'd1',
  type: 'policy',
  title: 'Acceptable use policy',
  version: '1.0',
  status: 'approved',
  control_codes: [],
  approved_by: 'u1',
  approved_at: '2026-12-10T00:00:00Z',
  file_name: 'aup.docx',
  hash: 'b'.repeat(64),
  requires_acceptance: true,
  accepted_by_me: false,
  acceptance_count: 3,
  created_at: '',
  updated_at: '',
  ...o,
});

describe('EvidenceView', () => {
  it('uploads a file as multipart with its title and control', async () => {
    let body = '';
    server.use(
      csrf,
      http.get(`${API}/evidence`, () => HttpResponse.json([evidence])),
      http.get(`${API}/documents`, () => HttpResponse.json([])),
      http.post(`${API}/evidence`, async ({ request }) => {
        body = await request.text();
        return HttpResponse.json(evidence, { status: 201 });
      }),
    );
    renderWith(<EvidenceView currentRole="engineer" />);
    await screen.findByText('MFA policy screenshot');
    const file = new File(['%PDF-1.4'], 'proof.pdf', { type: 'application/pdf' });
    fireEvent.change(screen.getByLabelText(/^file$/i), { target: { files: [file] } });
    fireEvent.change(screen.getByLabelText(/^title$/i), { target: { value: 'Firewall export' } });
    fireEvent.change(screen.getByLabelText(/control code/i), { target: { value: 'C-SEC-FW' } });
    fireEvent.click(screen.getByRole('button', { name: /^upload evidence$/i }));
    expect(await screen.findByText(/evidence uploaded/i)).toBeInTheDocument();
    expect(body).toMatch(/name="title"\r\n\r\nFirewall export/);
    expect(body).toMatch(/name="control_code"\r\n\r\nC-SEC-FW/);
    expect(body).toMatch(/name="file"; filename="proof.pdf"/);
  });

  it('asks for a file before uploading and shows server errors', async () => {
    server.use(
      csrf,
      http.get(`${API}/evidence`, () => HttpResponse.json([])),
      http.get(`${API}/documents`, () => HttpResponse.json([])),
      http.post(`${API}/evidence`, () =>
        HttpResponse.json({ error: { code: 'invalid', message: 'Invalid', fields: { file: ['Upload a PDF, PNG, JPEG or Word (.docx) file.'] } } }, { status: 400 }),
      ),
    );
    renderWith(<EvidenceView currentRole="admin" />);
    fireEvent.click(await screen.findByRole('button', { name: /^upload evidence$/i }));
    expect(await screen.findByText(/choose a file to upload/i)).toBeInTheDocument();
    const uploadForm = screen.getByRole('form', { name: /^upload evidence$/i });
    fireEvent.change(within(uploadForm).getByLabelText(/^file$/i), { target: { files: [new File(['x'], 'x.exe')] } });
    fireEvent.click(screen.getByRole('button', { name: /^upload evidence$/i }));
    expect(await screen.findByText(/upload a pdf, png, jpeg or word/i)).toBeInTheDocument();
  });

  it('downloads through a short-lived link', async () => {
    let linkRequested = false;
    server.use(
      http.get(`${API}/evidence`, () => HttpResponse.json([evidence])),
      http.get(`${API}/documents`, () => HttpResponse.json([])),
      http.get(`${API}/evidence/e1/download`, () => {
        linkRequested = true;
        return HttpResponse.json({ url: '/api/v1/evidence/e1/file?token=abc', expires_in: 300 });
      }),
    );
    renderWith(<EvidenceView currentRole="auditor" />);
    fireEvent.click(await screen.findByRole('button', { name: /download mfa policy screenshot/i }));
    await waitFor(() => expect(linkRequested).toBe(true));
  });

  it('is read-only for auditors: no upload, approval or acceptance', async () => {
    server.use(
      http.get(`${API}/evidence`, () => HttpResponse.json([evidence])),
      http.get(`${API}/documents`, () => HttpResponse.json([doc(), doc({ id: 'd2', title: 'Draft notice', status: 'draft' })])),
    );
    renderWith(<EvidenceView currentRole="auditor" />);
    await screen.findByText('Draft notice');
    expect(screen.queryByRole('button', { name: /^upload evidence$/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /approve/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /accept/i })).not.toBeInTheDocument();
  });

  it('lets an employee accept a policy and a lead approve a draft', async () => {
    let accepted = false;
    let approved = false;
    server.use(
      csrf,
      http.get(`${API}/evidence`, () => HttpResponse.json([])),
      http.get(`${API}/documents`, () =>
        HttpResponse.json([doc({ accepted_by_me: accepted }), doc({ id: 'd2', title: 'Draft notice', status: approved ? 'approved' : 'draft', requires_acceptance: false })]),
      ),
      http.post(`${API}/documents/d1/accept`, () => {
        accepted = true;
        return HttpResponse.json(doc({ accepted_by_me: true }));
      }),
      http.post(`${API}/documents/d2/approve`, () => {
        approved = true;
        return HttpResponse.json(doc({ id: 'd2' }));
      }),
    );
    const { unmount } = renderWith(<EvidenceView currentRole="employee" />);
    fireEvent.click(await screen.findByRole('button', { name: /i have read and accept acceptable use policy/i }));
    expect(await screen.findByText(/you accepted this/i)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /approve/i })).not.toBeInTheDocument();
    unmount();

    renderWith(<EvidenceView currentRole="dpo" />);
    fireEvent.click(await screen.findByRole('button', { name: /approve draft notice/i }));
    await waitFor(() => expect(approved).toBe(true));
  });

  it('has no serious accessibility violations', async () => {
    server.use(
      http.get(`${API}/evidence`, () => HttpResponse.json([evidence])),
      http.get(`${API}/documents`, () => HttpResponse.json([doc()])),
    );
    const { container } = renderWith(<EvidenceView currentRole="admin" />);
    await screen.findByText('MFA policy screenshot');
    await screen.findByText('Acceptable use policy');
    expect(await seriousViolations(container)).toEqual([]);
  });
});

// ---------------------------------------------------------------------------

const checklist: Checklist = {
  assessment_id: 'a1',
  evaluated: true,
  groups: [
    {
      area: 'security',
      controls: [
        { code: 'C-SEC-MFA', name: 'Multi-factor authentication', type: 'technical', status: 'fail', requirement_ids: ['R-9.2c'], open_tasks: 1, due_at: '2026-12-31T00:00:00Z', owner_name: 'Bilal', evidence_count: 2, document_count: 0 },
        { code: 'C-SEC-ENC', name: 'Encryption at rest', type: 'technical', status: 'pass', requirement_ids: ['R-9.2a'], open_tasks: 0, due_at: null, owner_name: '', evidence_count: 1, document_count: 1 },
      ],
    },
  ],
};

describe('ChecklistView', () => {
  it('lists controls by area with status, owner and evidence', async () => {
    server.use(http.get(`${API}/checklist`, () => HttpResponse.json(checklist)));
    renderWith(<ChecklistView />);
    expect(await screen.findByRole('heading', { name: /security safeguards/i })).toBeInTheDocument();
    expect(screen.getByText('Multi-factor authentication')).toBeInTheDocument();
    expect(screen.getByLabelText('Fail')).toBeInTheDocument();
    expect(screen.getByLabelText('Pass')).toBeInTheDocument();
    expect(screen.getByText('Bilal')).toBeInTheDocument();
    expect(screen.getByText(/2 files · 0 documents/)).toBeInTheDocument();
  });

  it('asks for an evaluation first', async () => {
    server.use(http.get(`${API}/checklist`, () => HttpResponse.json({ ...checklist, evaluated: false })));
    renderWith(<ChecklistView />);
    expect(await screen.findByText(/evaluate your assessment on the findings page/i)).toBeInTheDocument();
  });

  it('has no serious accessibility violations', async () => {
    server.use(http.get(`${API}/checklist`, () => HttpResponse.json(checklist)));
    const { container } = renderWith(<ChecklistView />);
    await screen.findByText('Multi-factor authentication');
    expect(await seriousViolations(container)).toEqual([]);
  });
});
