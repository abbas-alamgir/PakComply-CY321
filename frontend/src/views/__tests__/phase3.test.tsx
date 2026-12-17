import { describe, expect, it } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { http, HttpResponse } from 'msw';
import axe from 'axe-core';
import { server } from '../../mocks/server';
import type { Activity, PolicyAnalysis, PolicyDocument, Vendor } from '../../api/inventory';
import { InventoryView } from '../InventoryView';
import { PolicyView } from '../PolicyView';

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

const activity: Activity = {
  id: 'act1', name: 'Customer KYC', purpose: 'Verify identity', legal_basis: 'consent', legal_basis_note: '',
  categories: ['c1'], data_stores: [], vendors: [], subject_types: [], retention_period_days: 365,
  retention_mechanism: 'Auto delete', cross_border: false, destination_countries: [], children_data: false,
  age_verification: false, parental_consent: false, automated_decisions: false, explicit_consent_obtained: false,
  sensitive_condition: '', owner: null, highest_data_class: 'sensitive', created_at: '', updated_at: '',
};
const vendor: Vendor = {
  id: 'v1', name: 'Zendesk', role: 'processor', country: 'US', handles_personal_data: true, contract_evidence: null,
  security_review_evidence: null, last_review_at: null, listed_in_notice: false, listed_in_notice_source: 'analyzer',
  created_at: '', updated_at: '',
};
const policy: PolicyDocument = {
  id: 'p1', source: 'paste', url: '', file_ref: '', text: 'We collect your name.', text_hash: 'x', language: 'en',
  version: 1, uploaded_at: '2026-12-17T10:00:00Z', uploaded_by: null, latest_score: 7 / 9,
};
const items = ['data_collected', 'legal_basis_and_retention', 'data_source', 'cross_border_transfers',
  'rights_and_contact', 'third_parties', 'restriction_choices', 'obligatory_or_voluntary', 'refusal_consequences'];
const analysis: PolicyAnalysis = {
  id: 'an1', policy_document: 'p1', analyzer: 'keyword', model_name: '', score: 7 / 9, created_at: '',
  result_json: {
    items: Object.fromEntries(items.map((k) => [k, {
      status: k === 'cross_border_transfers' || k === 'third_parties' ? 'missing' : 'present',
      quotes: k === 'data_collected' ? [{ text: 'We collect your name.', start: 0, end: 21 }] : [], reason: '' }])),
    notice_items: items, extra_items: [], missing: ['cross_border_transfers', 'third_parties'],
    languages: { primary: 'en', english: true, urdu: false, other_language: false },
    named_vendors: [], unnamed_vendors: ['Zendesk'], undisclosed_transfer_countries: [], dropped_quotes: 0, note: '',
  },
};

describe('InventoryView', () => {
  it('lists activities, posts a new one and is accessible', async () => {
    let posted: unknown = null;
    server.use(
      csrf,
      http.get(`${API}/activities`, () => HttpResponse.json([activity])),
      http.get(`${API}/data-categories`, () => HttpResponse.json([])),
      http.post(`${API}/activities`, async ({ request }) => {
        posted = await request.json();
        return HttpResponse.json(activity, { status: 201 });
      }),
    );
    const { container } = renderWith(<InventoryView currentRole="dpo" />);
    expect(await screen.findByText('Customer KYC')).toBeInTheDocument();
    fireEvent.change(screen.getAllByLabelText('Name')[0], { target: { value: 'Payroll' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(posted).toMatchObject({ name: 'Payroll' }));
    expect(await seriousViolations(container)).toEqual([]);
  });

  it('shows CSV import errors by row', async () => {
    server.use(
      csrf,
      http.get(`${API}/activities`, () => HttpResponse.json([])),
      http.get(`${API}/data-categories`, () => HttpResponse.json([])),
      http.post(`${API}/activities/import-csv`, () => HttpResponse.json(
        { error: { code: 'csv_invalid', message: 'Nothing was imported.', fields: {} },
          rows: [{ row: 3, errors: { legal_basis: ['Not a valid choice.'] } }] }, { status: 400 })),
    );
    renderWith(<InventoryView currentRole="admin" />);
    const input = await screen.findByLabelText('Import CSV');
    fireEvent.change(input, { target: { files: [new File(['name\n'], 'r.csv', { type: 'text/csv' })] } });
    expect(await screen.findByText(/Row 3/)).toHaveTextContent('legal_basis: Not a valid choice.');
  });

  it('hides editing from auditors and shows vendors read-only', async () => {
    server.use(csrf, http.get(`${API}/activities`, () => HttpResponse.json([])),
      http.get(`${API}/vendors`, () => HttpResponse.json([vendor])));
    renderWith(<InventoryView currentRole="auditor" />);
    expect(screen.queryByRole('button', { name: 'Save' })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('tab', { name: 'Vendors' }));
    expect(await screen.findByText('Zendesk')).toBeInTheDocument();
    expect(screen.queryByRole('combobox')).not.toBeInTheDocument();
  });
});

describe('PolicyView', () => {
  it('shows each item status, quotes and unnamed vendors', async () => {
    server.use(csrf, http.get(`${API}/policies`, () => HttpResponse.json([policy])),
      http.get(`${API}/policies/p1/analysis`, () => HttpResponse.json(analysis)));
    const { container } = renderWith(<PolicyView currentRole="auditor" />);
    expect(await screen.findByText('Score: 7 of 9 items present')).toBeInTheDocument();
    expect(screen.getAllByText('Missing')).toHaveLength(2);
    expect(screen.getByText('We collect your name.', { selector: 'mark' })).toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent('Zendesk');
    expect(screen.queryByRole('button', { name: 'Analyse' })).not.toBeInTheDocument();
    expect(await seriousViolations(container)).toEqual([]);
  });

  it('adds pasted text and analyses it', async () => {
    let analysed = false;
    server.use(csrf,
      http.get(`${API}/policies`, () => HttpResponse.json([])),
      http.post(`${API}/policies`, () => HttpResponse.json(policy, { status: 201 })),
      http.post(`${API}/policies/p1/analyze`, () => { analysed = true; return HttpResponse.json(analysis, { status: 201 }); }),
      http.get(`${API}/policies/p1/analysis`, () => HttpResponse.json(analysis)));
    renderWith(<PolicyView currentRole="admin" />);
    fireEvent.change(screen.getByLabelText('Notice text'), { target: { value: 'We collect your name.' } });
    fireEvent.click(screen.getByRole('button', { name: 'Analyse' }));
    await waitFor(() => expect(analysed).toBe(true));
  });
});
