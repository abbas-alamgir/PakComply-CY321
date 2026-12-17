import { describe, it, expect, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import { http, HttpResponse } from 'msw';
import { server } from '../mocks/server';
import { Me } from '../api/auth';
import { App } from '../App';

const API = '/api/v1';

const me = (overrides: Partial<Me> = {}): Me => ({
  id: 'u1',
  email: 'ayesha@indus.pk',
  name: 'Ayesha Khan',
  role: 'admin',
  organisation: { id: 't1', name: 'Indus Logistics', sector: '', size: '', approx_data_subjects: '', onboarded_at: '2026-01-01T00:00:00Z', created_at: '' },
  mfa_enabled: true,
  mfa_required: true,
  mfa_setup_required: false,
  ...overrides,
});

const notSignedIn = () =>
  HttpResponse.json(
    { error: { code: 'not_authenticated', message: 'Sign in to continue.', fields: {} } },
    { status: 401 },
  );

describe('App auth gate', () => {
  beforeEach(() => window.history.pushState({}, '', '/'));

  it('sends signed-out visitors to the sign-in page', async () => {
    server.use(http.get(`${API}/auth/me`, notSignedIn));
    render(<App />);
    expect(await screen.findByRole('heading', { name: /sign in to pakcomply/i })).toBeInTheDocument();
    expect(window.location.pathname).toBe('/login');
  });

  it('opens a reset link without signing in', async () => {
    window.history.pushState({}, '', '/reset-password?uid=MQ&token=abc');
    server.use(http.get(`${API}/auth/me`, notSignedIn));
    render(<App />);
    expect(await screen.findByRole('heading', { name: /choose a new password/i })).toBeInTheDocument();
  });

  it('takes the role from the server and has no role picker', async () => {
    server.use(http.get(`${API}/auth/me`, () => HttpResponse.json(me({ role: 'auditor', mfa_required: false }))));
    render(<App />);
    expect(await screen.findByText('Ayesha Khan')).toBeInTheDocument();
    expect(screen.getByText('Auditor (read-only)')).toBeInTheDocument();
    expect(screen.getByText('Indus Logistics')).toBeInTheDocument();
    expect(screen.queryByRole('combobox', { name: /role/i })).not.toBeInTheDocument();
  });

  it('forces MFA setup before the app when the role requires it', async () => {
    server.use(
      http.get(`${API}/auth/me`, () => HttpResponse.json(me({ mfa_enabled: false, mfa_setup_required: true }))),
    );
    render(<App />);
    expect(await screen.findByRole('heading', { name: /set up two-step sign-in/i })).toBeInTheDocument();
    expect(screen.queryByRole('navigation', { name: /main navigation/i })).not.toBeInTheDocument();
  });

  it('signs out and returns to the sign-in page', async () => {
    let signedIn = true;
    server.use(
      http.get(`${API}/auth/me`, () => (signedIn ? HttpResponse.json(me()) : notSignedIn())),
      http.post(`${API}/auth/logout`, () => {
        signedIn = false;
        return new HttpResponse(null, { status: 204 });
      }),
    );
    render(<App />);
    fireEvent.click(await screen.findByRole('button', { name: /sign out/i }));
    await waitFor(() => expect(window.location.pathname).toBe('/login'));
    expect(await screen.findByRole('heading', { name: /sign in to pakcomply/i })).toBeInTheDocument();
  });

  it('sends an administrator of an unscoped organisation to the scoping questions first', async () => {
    const org = { ...me().organisation!, onboarded_at: null };
    server.use(
      http.get(`${API}/auth/me`, () => HttpResponse.json(me({ organisation: org }))),
      http.get(`${API}/org/scope`, () =>
        HttpResponse.json({
          pakistan_presence: 'established', personal_use_only: false, role: 'controller', handles_children: false,
          handles_sensitive: false, handles_critical: false, sends_data_abroad: false, uses_automated_decisions: false,
          processes_biometric_data: false, significant_flag: false, approx_data_subjects: '', in_scope: true,
          onboarded_at: null,
        }),
      ),
    );
    render(<App />);
    expect(await screen.findByRole('heading', { name: /scope your organisation/i })).toBeInTheDocument();
    expect(window.location.pathname).toBe('/onboarding');
    const nav = screen.getByRole('navigation', { name: /main navigation/i });
    expect(within(nav).getByRole('link', { name: /questionnaire/i })).toHaveAttribute('href', '/questionnaire');
    expect(within(nav).getByRole('link', { name: /rulebook/i })).toHaveAttribute('href', '/rulebook');
  });

  it('shows a retry when the server cannot be reached', async () => {
    server.use(http.get(`${API}/auth/me`, () => HttpResponse.error()));
    render(<App />);
    expect(await screen.findByText(/cannot reach the pakcomply server/i, {}, { timeout: 4000 })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /retry/i })).toBeInTheDocument();
  });
});
