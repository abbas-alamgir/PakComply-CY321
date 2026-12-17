import { describe, expect, it } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { http, HttpResponse } from 'msw';
import axe from 'axe-core';
import { server } from '../../mocks/server';
import type { Breach, NotificationDraft, SubjectRequest } from '../../api/privacyOps';
import { BreachesView } from '../BreachesView';
import { RequestsView } from '../RequestsView';

const API = '/api/v1';
const csrf = http.get(`${API}/auth/csrf`, () => new HttpResponse(null, { status: 204 }));
const renderWith = (ui: React.ReactElement) => {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={queryClient}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>);
};
const seriousViolations = async (container: HTMLElement) =>
  (await axe.run(container)).violations.filter((v) => v.impact === 'critical' || v.impact === 'serious');

const clock = (pct: number, overdue = false) => ({ start: '', due: '', elapsed_pct: pct, remaining_seconds: overdue ? -3600 * 5 : 3600 * 30,
  overdue, reached: [] });
const breach: Breach = {
  id: 'b1', reference: 'BR-2026-0001', detected_at: '', aware_at: '', description: 'Storage bucket exposed invoices.',
  data_categories: [], approx_subjects: null, approx_records: null, consequences: '', measures: '',
  commission_notified_at: null, subjects_notified_at: null, delay_reason: '', status: 'open', owner: null,
  notification_approved_at: null, notification_approved_by: null, closed_at: null, clock: clock(105, true),
  created_at: '', updated_at: '',
};
const draft: NotificationDraft = {
  items: { nature: 'n', dpo_contact: 'd', consequences: 'c', measures: 'm' },
  text: '1. Nature of the breach (s.13(3)(a))', approved_at: null, approved_by: null,
};
const request: SubjectRequest = {
  id: 'r1', reference: 'DSR-2026-0001', type: 'access', received_at: '', due_at: '2026-12-30T00:00:00Z',
  extended_due_at: null, effective_due_at: '2026-12-30T00:00:00Z', extension_reason: '', commission_notified_at: null,
  status: 'open', outcome: '', refusal_reason: '', closed_at: null, owner: null, clock: clock(50), created_at: '', updated_at: '',
};

describe('BreachesView', () => {
  it('shows the overdue clock, shows the server error when closing without a reason, and is accessible', async () => {
    server.use(csrf,
      http.get(`${API}/breaches`, () => HttpResponse.json([breach])),
      http.get(`${API}/breaches/b1/notification-draft`, () => HttpResponse.json(draft)),
      http.patch(`${API}/breaches/b1`, () => HttpResponse.json({ error: { code: 'validation_error',
        message: 'The 72-hour deadline has passed without a timely notice. Record the reason for the delay.',
        fields: { delay_reason: ['x'] } } }, { status: 400 })));
    const { container } = renderWith(<BreachesView currentRole="dpo" />);
    expect(await screen.findByRole('progressbar', { name: /BR-2026-0001/ })).toHaveAttribute('aria-valuetext', 'Overdue by 5 hours');
    fireEvent.click(screen.getByRole('button', { name: 'Open BR-2026-0001' }));
    expect(await screen.findByText(/s\.13\(3\)\(a\)/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Close breach' }));
    expect(await screen.findByText(/Record the reason for the delay/)).toBeInTheDocument();
    expect(await seriousViolations(container)).toEqual([]);
  });

  it('auditors see breaches without forms', async () => {
    server.use(csrf, http.get(`${API}/breaches`, () => HttpResponse.json([breach])));
    renderWith(<BreachesView currentRole="auditor" />);
    expect(await screen.findByText('BR-2026-0001')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Save' })).not.toBeInTheDocument();
  });
});

describe('RequestsView', () => {
  it('logs a request and refuses one with a listed ground', async () => {
    let created: unknown = null;
    let patched: unknown = null;
    server.use(csrf,
      http.get(`${API}/requests`, () => HttpResponse.json([request])),
      http.post(`${API}/requests`, async ({ request: r }) => { created = await r.json(); return HttpResponse.json(request, { status: 201 }); }),
      http.patch(`${API}/requests/r1`, async ({ request: r }) => { patched = await r.json(); return HttpResponse.json(request); }));
    const { container } = renderWith(<RequestsView currentRole="admin" />);
    expect(await screen.findByText('DSR-2026-0001')).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Type'), { target: { value: 'erasure' } });
    fireEvent.click(screen.getByRole('button', { name: 'Log request' }));
    await waitFor(() => expect(created).toEqual({ type: 'erasure' }));
    fireEvent.change(screen.getByLabelText('Action for DSR-2026-0001'), { target: { value: 'refuse' } });
    fireEvent.change(screen.getByLabelText('Ground for refusal'), { target: { value: 'identity_not_verified' } });
    fireEvent.click(screen.getByRole('button', { name: 'Confirm' }));
    await waitFor(() => expect(patched).toEqual({ status: 'refused', refusal_reason: 'identity_not_verified' }));
    expect(await seriousViolations(container)).toEqual([]);
  });
});
