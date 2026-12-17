import { describe, expect, it } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { http, HttpResponse } from 'msw';
import axe from 'axe-core';
import { server } from '../../mocks/server';
import type { AlertRecord, Dashboard, ReportRecord } from '../../api/reporting';
import { DashboardView } from '../DashboardView';
import { ReportsView } from '../ReportsView';
import { AlertsView } from '../AlertsView';

const API = '/api/v1';
const csrf = http.get(`${API}/auth/csrf`, () => new HttpResponse(null, { status: 204 }));
const renderWith = (ui: React.ReactElement) => {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={queryClient}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>);
};
const seriousViolations = async (container: HTMLElement) =>
  (await axe.run(container)).violations.filter((v) => v.impact === 'critical' || v.impact === 'serious');

const clock = { start: '', due: '', elapsed_pct: 40, remaining_seconds: 3600 * 60, overdue: false, reached: [] };
const dashboard: Dashboard = {
  assessment_id: 'a1', framework_version: '2023-draft.1', readiness_pct: 42.5, weighted_score: 61,
  status_counts: { fail: 2, pass: 3 }, open_findings: 2,
  top_risks: [{ requirement_id: 'R-9.2c', ref: 's.9(2)(c)', title: 'Access control', status: 'fail', risk_band: 'high', risk_score: 9 }],
  by_chapter: [{ area: 'security', counts: { fail: 2, pass: 3 } }], mismatch_count: 1,
  trend: [{ assessment_id: 'a1', started_at: '2026-12-01T00:00:00Z', readiness_pct: 42.5, weighted_score: 61 }],
  integrations: [{ id: 'i1', type: 'aws', status: 'error', last_sync_at: null, last_error: 'timeout' }],
  devices: { total: 4, encrypted: 3, not_encrypted: 1, stale: 1 },
  open_breaches: [{ id: 'b1', reference: 'BR-2026-0001', status: 'open', clock, notified: false }],
  open_requests: [], disclaimer: 'draft',
};
const report: ReportRecord = { id: 'rp1', assessment: 'a1', language: 'en', status: 'ready', sha256: 'abcdef0123456789abcd',
  size_bytes: 1000, page_count: 7, error: '', created_by: null, created_at: '2026-12-17T10:00:00Z' };
const alert: AlertRecord = { id: 'al1', type: 'clock', severity: 'critical', title: 'Breach BR-2026-0001 is past the 72-hour deadline',
  message: '', object_type: 'breach', object_id: 'b1', created_at: '2026-12-17T10:00:00Z', read: false };

describe('DashboardView', () => {
  it('shows the scores, top risks, clocks and integration health accessibly', async () => {
    server.use(csrf, http.get(`${API}/dashboard`, () => HttpResponse.json(dashboard)));
    const { container } = renderWith(<DashboardView />);
    expect(await screen.findByText('42.5%')).toBeInTheDocument();
    expect(screen.getByText('Access control')).toBeInTheDocument();
    expect(screen.getByText('3/4')).toBeInTheDocument();
    expect(screen.getByRole('progressbar', { name: /BR-2026-0001/ })).toBeInTheDocument();
    expect(screen.getByText(/timeout/)).toBeInTheDocument();
    expect(await seriousViolations(container)).toEqual([]);
  });
});

describe('ReportsView', () => {
  it('lists reports with a download link and generates an Urdu report', async () => {
    let body: unknown = null;
    server.use(csrf, http.get(`${API}/dashboard`, () => HttpResponse.json(dashboard)),
      http.get(`${API}/reports`, () => HttpResponse.json([report])),
      http.post(`${API}/assessments/a1/report`, async ({ request }) => { body = await request.json(); return HttpResponse.json(report, { status: 201 }); }));
    const { container } = renderWith(<ReportsView currentRole="dpo" />);
    expect(await screen.findByRole('link', { name: 'Download' })).toHaveAttribute('href', '/api/v1/reports/rp1/download');
    fireEvent.change(screen.getByLabelText('Language'), { target: { value: 'ur' } });
    await waitFor(() => expect(screen.getByRole('button', { name: 'Generate a report' })).toBeEnabled());
    fireEvent.click(screen.getByRole('button', { name: 'Generate a report' }));
    await waitFor(() => expect(body).toEqual({ language: 'ur' }));
    expect(await seriousViolations(container)).toEqual([]);
  });

  it('hides generation from auditors', async () => {
    server.use(csrf, http.get(`${API}/dashboard`, () => HttpResponse.json(dashboard)),
      http.get(`${API}/reports`, () => HttpResponse.json([])));
    renderWith(<ReportsView currentRole="auditor" />);
    expect(await screen.findByText('No reports yet.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Generate a report' })).not.toBeInTheDocument();
  });
});

describe('AlertsView', () => {
  it('marks an alert read and saves email preferences', async () => {
    let readCalled = false;
    let prefs: unknown = null;
    server.use(csrf, http.get(`${API}/alerts`, () => HttpResponse.json([alert])),
      http.get(`${API}/alerts/preferences`, () => HttpResponse.json({ email_types: ['clock'] })),
      http.post(`${API}/alerts/al1/read`, () => { readCalled = true; return new HttpResponse(null, { status: 204 }); }),
      http.put(`${API}/alerts/preferences`, async ({ request }) => { const b = (await request.json()) as { email_types: string[] }; prefs = b; return HttpResponse.json(b); }));
    const { container } = renderWith(<AlertsView currentRole="admin" />);
    fireEvent.click(await screen.findByRole('button', { name: /Mark read/ }));
    await waitFor(() => expect(readCalled).toBe(true));
    fireEvent.click(await screen.findByLabelText('Mismatch'));
    await waitFor(() => expect(prefs).toEqual({ email_types: ['clock', 'mismatch'] }));
    expect(await seriousViolations(container)).toEqual([]);
  });
});
