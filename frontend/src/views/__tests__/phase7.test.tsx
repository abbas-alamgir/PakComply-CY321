import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { http, HttpResponse } from 'msw';
import axe from 'axe-core';
import { server } from '../../mocks/server';
import type { IntegrationRecord } from '../../api/integrations';
import { ConnectorsView } from '../ConnectorsView';

const API = '/api/v1';
const csrf = http.get(`${API}/auth/csrf`, () => new HttpResponse(null, { status: 204 }));
const renderWith = (ui: React.ReactElement) => {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={queryClient}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>);
};
const seriousViolations = async (container: HTMLElement) =>
  (await axe.run(container)).violations.filter((v) => v.impact === 'critical' || v.impact === 'serious');

const google: IntegrationRecord = {
  id: 'i1', type: 'google_workspace', type_display: 'Google Workspace', status: 'error', health: 'error',
  schedule: 'daily', has_credential: true, config_json: { admin_email: 'a@demo.pk' }, last_sync_at: null,
  last_run_at: '2026-12-17T02:00:00Z', last_error: 'Google Workspace refused the credential (HTTP 401).',
  resources_count: 0, last_run: null,
};

describe('ConnectorsView', () => {
  it('adds a connector, sends the credential once and runs it', async () => {
    let created: Record<string, unknown> | null = null;
    let ran = false;
    server.use(csrf, http.get(`${API}/integrations`, () => HttpResponse.json([google])),
      http.post(`${API}/integrations`, async ({ request }) => {
        created = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({ ...google, id: 'i2', type: 'aws' }, { status: 201 });
      }),
      http.post(`${API}/integrations/i1/run`, () => { ran = true; return HttpResponse.json(google, { status: 202 }); }));
    const { container } = renderWith(<ConnectorsView currentRole="engineer" />);
    expect(await screen.findByText('Google Workspace refused the credential (HTTP 401).')).toBeInTheDocument();
    expect(screen.getByText('Error')).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Service'), { target: { value: 'aws' } });
    fireEvent.change(screen.getByLabelText('Read-only credential (JSON)'),
      { target: { value: '{"role_arn": "arn:aws:iam::123456789012:role/R", "external_id": "x"}' } });
    fireEvent.change(screen.getByLabelText('Regions (comma separated; empty = all enabled)'),
      { target: { value: 'ap-south-1, me-central-1' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save connector' }));
    await waitFor(() => expect(created).not.toBeNull());
    expect(created).toMatchObject({ type: 'aws', schedule: 'daily', config_json: { regions: ['ap-south-1', 'me-central-1'] },
      credential: { external_id: 'x' } });
    await waitFor(() => expect((screen.getByLabelText('Read-only credential (JSON)') as HTMLTextAreaElement).value).toBe(''));

    fireEvent.click(screen.getByRole('button', { name: 'Run Google Workspace now' }));
    await waitFor(() => expect(ran).toBe(true));
    expect(await seriousViolations(container)).toEqual([]);
  });

  it('rejects a credential that is not JSON without calling the API', async () => {
    const post = vi.fn();
    server.use(csrf, http.get(`${API}/integrations`, () => HttpResponse.json([])),
      http.post(`${API}/integrations`, () => { post(); return HttpResponse.json({}); }));
    renderWith(<ConnectorsView currentRole="admin" />);
    expect(await screen.findByText('No connectors yet.')).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Read-only credential (JSON)'), { target: { value: 'not json' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save connector' }));
    expect(await screen.findByText('Paste the credential as JSON.')).toBeInTheDocument();
    expect(post).not.toHaveBeenCalled();
  });

  it('is read-only for auditors and DPOs', async () => {
    server.use(http.get(`${API}/integrations`, () => HttpResponse.json([google])));
    for (const role of ['auditor', 'dpo'] as const) {
      const { unmount } = renderWith(<ConnectorsView currentRole={role} />);
      expect(await screen.findByText('Google Workspace')).toBeInTheDocument();
      expect(screen.queryByRole('button', { name: /Run|Save|Disable/ })).toBeNull();
      unmount();
    }
  });

  it('explains a 403 for employees', async () => {
    server.use(http.get(`${API}/integrations`, () => HttpResponse.json({ detail: 'no' }, { status: 403 })));
    renderWith(<ConnectorsView currentRole="employee" />);
    expect(await screen.findByText('Your role cannot view connectors.')).toBeInTheDocument();
  });
});
