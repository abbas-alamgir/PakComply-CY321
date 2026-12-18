import { describe, expect, it } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { http, HttpResponse } from 'msw';
import axe from 'axe-core';
import { server } from '../../mocks/server';
import type { AuditorGrant } from '../../api/portal';
import { PortalView } from '../PortalView';
import { PublicTrustView } from '../PublicTrustView';

const API = '/api/v1';
const csrf = http.get(`${API}/auth/csrf`, () => new HttpResponse(null, { status: 204 }));
const renderAt = (ui: React.ReactElement, path = '/', route = '/') => {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={queryClient}><MemoryRouter initialEntries={[path]}>
    <Routes><Route path={route} element={ui} /></Routes></MemoryRouter></QueryClientProvider>);
};
const seriousViolations = async (container: HTMLElement) =>
  (await axe.run(container)).violations.filter((v) => v.impact === 'critical' || v.impact === 'serious');

const grant: AuditorGrant = {
  id: 'g1', user: 'u1', user_email: 'auditor@kpmg.pk', scope: ['all'], starts_at: '2026-12-01T00:00:00Z',
  expires_at: '2027-01-15T00:00:00Z', granted_by_email: 'admin@demo.pk', revoked_at: null, state: 'active',
  created_at: '2026-12-01T00:00:00Z',
};
const trust = { enabled: false, slug: '', headline: '', contact_email: '', published_controls: [], updated_at: null, public_url: '' };
const checklist = { assessment_id: 'a1', evaluated: true, groups: [{ area: 'security', controls: [
  { code: 'C-SEC-ENCRYPT', name: 'Encryption', type: 'technical', status: 'pass', requirement_ids: [], open_tasks: 0,
    due_at: null, owner_name: '', evidence_count: 1, document_count: 0 },
  { code: 'C-BREACH-01', name: 'Breach plan', type: 'process', status: 'fail', requirement_ids: [], open_tasks: 1,
    due_at: null, owner_name: '', evidence_count: 0, document_count: 0 }] }] };

const adminHandlers = (calls: Record<string, unknown>) => [
  csrf,
  http.get(`${API}/auditor-grants`, () => HttpResponse.json([grant])),
  http.post(`${API}/auditor-grants`, async ({ request }) => {
    calls.grant = await request.json();
    return HttpResponse.json({ ...grant, id: 'g2' }, { status: 201 });
  }),
  http.delete(`${API}/auditor-grants/g1`, () => { calls.revoked = true; return new HttpResponse(null, { status: 204 }); }),
  http.get(`${API}/users`, () => HttpResponse.json({ results: [
    { id: 'u1', email: 'auditor@kpmg.pk', name: 'Sana', role: 'auditor' },
    { id: 'u2', email: 'eng@demo.pk', name: 'Eng', role: 'engineer' }] })),
  http.get(`${API}/trust-page`, () => HttpResponse.json(trust)),
  http.put(`${API}/trust-page`, async ({ request }) => {
    calls.trust = await request.json();
    return HttpResponse.json({ ...trust, ...(calls.trust as object), public_url: '/trust/demo' });
  }),
  http.get(`${API}/checklist`, () => HttpResponse.json(checklist)),
  http.get(`${API}/org`, () => HttpResponse.json({ name: 'Demo', ai_rewording: false, ai_available: false })),
  http.get(`${API}/org/deletion`, () => HttpResponse.json({ scheduled: false, scheduled_for: null, requested_at: null })),
  http.post(`${API}/org/deletion`, async ({ request }) => {
    calls.deletion = await request.json();
    return HttpResponse.json({ scheduled: true, scheduled_for: '2027-01-17T00:00:00Z', requested_at: null }, { status: 202 });
  }),
];

describe('PortalView', () => {
  it('grants and revokes auditor access, publishes chosen controls and schedules deletion', async () => {
    const calls: Record<string, unknown> = {};
    server.use(...adminHandlers(calls));
    const { container } = renderAt(<PortalView currentRole="admin" />);
    expect(await screen.findByText('auditor@kpmg.pk', {}, { timeout: 5000 })).toBeInTheDocument();
    expect(screen.getByText('Active')).toBeInTheDocument();

    await screen.findByRole('option', { name: 'Sana (auditor@kpmg.pk)' }, { timeout: 5000 });
    expect(screen.queryByRole('option', { name: /eng@demo.pk/ })).toBeNull();  // only auditors
    fireEvent.change(screen.getAllByLabelText('Auditor')[0], { target: { value: 'u1' } });
    fireEvent.click(screen.getByRole('button', { name: 'Grant access' }));
    await waitFor(() => expect(calls.grant).toMatchObject({ user: 'u1', scope: ['all'] }));

    fireEvent.click(screen.getByRole('button', { name: 'Revoke access for auditor@kpmg.pk' }));
    await waitFor(() => expect(calls.revoked).toBe(true));

    fireEvent.click(await screen.findByLabelText(/C-SEC-ENCRYPT/, {}, { timeout: 5000 }));
    fireEvent.click(screen.getByLabelText('Publish the trust page'));
    fireEvent.change(screen.getByLabelText('Address (lowercase letters, numbers, hyphens)'), { target: { value: 'demo' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save trust page' }));
    await waitFor(() => expect(calls.trust).toMatchObject({ enabled: true, slug: 'demo', published_controls: ['C-SEC-ENCRYPT'] }));

    expect(screen.getByLabelText('Tailor recommendation wording with AI')).toBeDisabled();
    fireEvent.change(screen.getByLabelText('Type the organisation name to confirm'), { target: { value: 'Demo' } });
    fireEvent.click(screen.getByRole('button', { name: 'Delete in 30 days' }));
    await waitFor(() => expect(calls.deletion).toEqual({ confirm_name: 'Demo' }));
    expect(await seriousViolations(container)).toEqual([]);
  });

  it('shows a DPO the grants without any management controls', async () => {
    server.use(...adminHandlers({}));
    renderAt(<PortalView currentRole="dpo" />);
    expect(await screen.findByText('auditor@kpmg.pk', {}, { timeout: 5000 })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Grant access' })).toBeNull();
    expect(screen.queryByRole('button', { name: /Revoke/ })).toBeNull();
    expect(screen.queryByText('Download all data (JSON and CSV)')).toBeNull();
  });
});

describe('PublicTrustView', () => {
  it('shows only the published controls, without sign-in', async () => {
    server.use(http.get(`${API}/public/trust/demo`, () => HttpResponse.json({
      organisation: 'Demo Pvt Ltd', headline: 'How we protect data', contact_email: 'privacy@demo.pk',
      updated_at: '2026-12-01T00:00:00Z', assessed_at: null, disclaimer: 'Not legal advice and not a certification.',
      controls: [{ code: 'C-SEC-ENCRYPT', name: 'Encryption', type: 'technical', status: 'met' }] })));
    const { container } = renderAt(<PublicTrustView />, '/trust/demo', '/trust/:slug');
    expect(await screen.findByRole('heading', { name: 'Demo Pvt Ltd' }, { timeout: 5000 })).toBeInTheDocument();
    expect(screen.getByText('Encryption')).toBeInTheDocument();
    expect(screen.getByText('Met')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'privacy@demo.pk' })).toHaveAttribute('href', 'mailto:privacy@demo.pk');
    expect(await seriousViolations(container)).toEqual([]);
  });

  it('says so when the page does not exist', async () => {
    server.use(http.get(`${API}/public/trust/nope`, () => HttpResponse.json({ error: { code: 'not_found', message: 'x' } }, { status: 404 })));
    renderAt(<PublicTrustView />, '/trust/nope', '/trust/:slug');
    expect(await screen.findByText('There is no trust page at this address.')).toBeInTheDocument();
  });
});
