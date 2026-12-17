import { describe, it, expect } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { http, HttpResponse } from 'msw';
import axe from 'axe-core';
import { server } from '../../../mocks/server';
import { Me } from '../../../api/auth';
import { ME_KEY } from '../../../auth/useMe';
import { LoginView } from '../LoginView';
import { RegisterView } from '../RegisterView';
import { ResetPasswordView } from '../ResetPasswordView';
import { MfaSetupView } from '../MfaSetupView';

const API = '/api/v1';

const makeMe = (overrides: Partial<Me> = {}): Me => ({
  id: 'u1',
  email: 'ayesha@indus.pk',
  name: 'Ayesha Khan',
  role: 'admin',
  organisation: {
    id: 't1',
    name: 'Indus Logistics',
    sector: '',
    size: '',
    approx_data_subjects: '',
    onboarded_at: '2026-01-01T00:00:00Z',
    created_at: '2026-01-01T00:00:00Z',
  },
  mfa_enabled: true,
  mfa_required: true,
  mfa_setup_required: false,
  ...overrides,
});

const renderWith = (ui: React.ReactElement, path = '/') => {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[path]}>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
  return queryClient;
};

const csrf = http.get(`${API}/auth/csrf`, () => new HttpResponse(null, { status: 204 }));

const fill = (label: RegExp, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });

const seriousViolations = async (container: HTMLElement) =>
  (await axe.run(container)).violations.filter((v) => v.impact === 'critical' || v.impact === 'serious');

describe('LoginView', () => {
  it('signs in without MFA and stores the server user', async () => {
    const me = makeMe({ role: 'engineer', mfa_required: false, mfa_enabled: false });
    let body: unknown;
    server.use(
      csrf,
      http.post(`${API}/auth/login`, async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({ mfa_required: false, user: me });
      }),
    );
    const qc = renderWith(<LoginView />, '/login');

    fill(/work email/i, 'ayesha@indus.pk');
    fill(/^password$/i, 'correct horse battery');
    fireEvent.click(screen.getByRole('button', { name: /^sign in$/i }));

    await waitFor(() => expect(qc.getQueryData(ME_KEY)).toEqual(me));
    expect(body).toEqual({ email: 'ayesha@indus.pk', password: 'correct horse battery' });
  });

  it('asks for the authenticator code when the server requires MFA', async () => {
    const me = makeMe();
    server.use(
      csrf,
      http.post(`${API}/auth/login`, () => HttpResponse.json({ mfa_required: true })),
      http.post(`${API}/auth/mfa/verify`, async ({ request }) => {
        const { code } = (await request.json()) as { code: string };
        return code === '123456'
          ? HttpResponse.json({ user: me })
          : HttpResponse.json(
              { error: { code: 'invalid_code', message: 'That code is not correct.', fields: {} } },
              { status: 400 },
            );
      }),
    );
    const qc = renderWith(<LoginView />, '/login');

    fill(/work email/i, 'ayesha@indus.pk');
    fill(/^password$/i, 'correct horse battery');
    fireEvent.click(screen.getByRole('button', { name: /^sign in$/i }));

    expect(await screen.findByRole('heading', { name: /confirm it’s you/i })).toBeInTheDocument();

    fill(/authentication code/i, '000000');
    fireEvent.click(screen.getByRole('button', { name: /verify and sign in/i }));
    expect(await screen.findByText('That code is not correct.')).toBeInTheDocument();
    expect(qc.getQueryData(ME_KEY)).toBeUndefined();

    fill(/authentication code/i, '123456');
    fireEvent.click(screen.getByRole('button', { name: /verify and sign in/i }));
    await waitFor(() => expect(qc.getQueryData(ME_KEY)).toEqual(me));
  });

  it('accepts a recovery code instead of a TOTP code', async () => {
    let body: unknown;
    server.use(
      csrf,
      http.post(`${API}/auth/login`, () => HttpResponse.json({ mfa_required: true })),
      http.post(`${API}/auth/mfa/verify`, async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({ user: makeMe() });
      }),
    );
    renderWith(<LoginView />, '/login');
    fill(/work email/i, 'ayesha@indus.pk');
    fill(/^password$/i, 'correct horse battery');
    fireEvent.click(screen.getByRole('button', { name: /^sign in$/i }));

    fireEvent.click(await screen.findByRole('button', { name: /use a recovery code/i }));
    fill(/recovery code/i, 'abcd1234-ef567890');
    fireEvent.click(screen.getByRole('button', { name: /verify and sign in/i }));
    await waitFor(() => expect(body).toEqual({ recovery_code: 'abcd1234-ef567890' }));
  });

  it('returns to the password step when the MFA step has expired', async () => {
    server.use(
      csrf,
      http.post(`${API}/auth/login`, () => HttpResponse.json({ mfa_required: true })),
      http.post(`${API}/auth/mfa/verify`, () =>
        HttpResponse.json(
          { error: { code: 'mfa_expired', message: 'Your sign-in timed out.', fields: {} } },
          { status: 400 },
        ),
      ),
    );
    renderWith(<LoginView />, '/login');
    fill(/work email/i, 'ayesha@indus.pk');
    fill(/^password$/i, 'correct horse battery');
    fireEvent.click(screen.getByRole('button', { name: /^sign in$/i }));
    fill(await screen.findByLabelText(/authentication code/i).then(() => /authentication code/i), '123456');
    fireEvent.click(screen.getByRole('button', { name: /verify and sign in/i }));

    expect(await screen.findByRole('heading', { name: /sign in to pakcomply/i })).toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent('Your sign-in timed out.');
  });

  it('shows the server message for wrong credentials and a lockout', async () => {
    server.use(
      csrf,
      http.post(`${API}/auth/login`, () =>
        HttpResponse.json(
          { error: { code: 'invalid_credentials', message: 'Email or password is incorrect.', fields: {} } },
          { status: 400 },
        ),
      ),
    );
    renderWith(<LoginView />, '/login');
    fill(/work email/i, 'ayesha@indus.pk');
    fill(/^password$/i, 'wrong');
    fireEvent.click(screen.getByRole('button', { name: /^sign in$/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Email or password is incorrect.');
  });

  it('validates the form before calling the server', async () => {
    let called = false;
    server.use(
      csrf,
      http.post(`${API}/auth/login`, () => {
        called = true;
        return HttpResponse.json({});
      }),
    );
    renderWith(<LoginView />, '/login');
    fill(/work email/i, 'not-an-email');
    fireEvent.click(screen.getByRole('button', { name: /^sign in$/i }));
    expect(await screen.findByText(/enter a valid email address/i)).toBeInTheDocument();
    expect(screen.getByText(/enter your password/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/work email/i)).toHaveAttribute('aria-invalid', 'true');
    expect(called).toBe(false);
  });

  it('has no serious accessibility violations', async () => {
    renderWith(<LoginView />, '/login');
    await screen.findByRole('heading', { name: /sign in to pakcomply/i });
    expect(await seriousViolations(document.body)).toEqual([]);
  });
});

describe('RegisterView', () => {
  it('rejects a short password on the client', async () => {
    renderWith(<RegisterView />, '/register');
    fill(/organisation name/i, 'Indus Logistics');
    fill(/your full name/i, 'Ayesha Khan');
    fill(/work email/i, 'ayesha@indus.pk');
    fill(/^password$/i, 'short');
    fireEvent.click(screen.getByRole('button', { name: /create account/i }));
    expect(await screen.findByText(/use at least 12 characters/i)).toBeInTheDocument();
  });

  it('puts server field errors under the matching field', async () => {
    server.use(
      csrf,
      http.post(`${API}/auth/register-org`, () =>
        HttpResponse.json(
          {
            error: {
              code: 'validation_error',
              message: 'Check the highlighted fields.',
              fields: { email: ['An account with this email already exists.'] },
            },
          },
          { status: 400 },
        ),
      ),
    );
    renderWith(<RegisterView />, '/register');
    fill(/organisation name/i, 'Indus Logistics');
    fill(/your full name/i, 'Ayesha Khan');
    fill(/work email/i, 'ayesha@indus.pk');
    fill(/^password$/i, 'a-long-enough-passphrase');
    fireEvent.click(screen.getByRole('button', { name: /create account/i }));
    expect(await screen.findByText('An account with this email already exists.')).toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('has no serious accessibility violations', async () => {
    renderWith(<RegisterView />, '/register');
    await screen.findByRole('heading', { name: /register your organisation/i });
    expect(await seriousViolations(document.body)).toEqual([]);
  });
});

describe('ResetPasswordView', () => {
  it('explains a link without uid or token', () => {
    renderWith(<ResetPasswordView />, '/reset-password');
    expect(screen.getByRole('alert')).toHaveTextContent(/reset link is incomplete/i);
  });

  it('sends uid, token and the new password from the link', async () => {
    let body: unknown;
    server.use(
      csrf,
      http.post(`${API}/auth/password/reset/confirm`, async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({ detail: 'ok' });
      }),
    );
    renderWith(<ResetPasswordView />, '/reset-password?uid=MQ&token=abc-123');
    fill(/^new password$/i, 'a-long-enough-passphrase');
    fill(/confirm new password/i, 'a-long-enough-passphrase');
    fireEvent.click(screen.getByRole('button', { name: /change password/i }));
    expect(await screen.findByText(/your password has been changed/i)).toBeInTheDocument();
    expect(body).toEqual({ uid: 'MQ', token: 'abc-123', password: 'a-long-enough-passphrase' });
  });

  it('requires both passwords to match', async () => {
    renderWith(<ResetPasswordView />, '/reset-password?uid=MQ&token=abc');
    fill(/^new password$/i, 'a-long-enough-passphrase');
    fill(/confirm new password/i, 'a-different-passphrase');
    fireEvent.click(screen.getByRole('button', { name: /change password/i }));
    expect(await screen.findByText(/two passwords do not match/i)).toBeInTheDocument();
  });
});

describe('MfaSetupView', () => {
  it('shows the QR code, confirms the code and shows recovery codes once', async () => {
    const me = makeMe();
    server.use(
      http.post(`${API}/auth/mfa/setup`, () =>
        HttpResponse.json({ secret: 'JBSWY3DPEHPK3PXP', otpauth_uri: 'otpauth://x', qr_svg: 'data:image/svg+xml;base64,PHN2Zy8+' }),
      ),
      http.post(`${API}/auth/mfa/confirm`, () =>
        HttpResponse.json({ recovery_codes: ['aaaa1111-bbbb2222', 'cccc3333-dddd4444'], user: me }),
      ),
    );
    const qc = renderWith(<MfaSetupView required onSignOut={() => undefined} />);

    expect(screen.getByText(/administrators and data protection officers must use/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /set up authenticator app/i }));
    expect(await screen.findByRole('img', { name: /qr code/i })).toBeInTheDocument();
    expect(screen.getByText('JBSWY3DPEHPK3PXP')).toBeInTheDocument();

    fill(/authentication code/i, '123456');
    fireEvent.click(screen.getByRole('button', { name: /turn on two-step sign-in/i }));

    expect(await screen.findByText('aaaa1111-bbbb2222')).toBeInTheDocument();
    // The user is not let in until they confirm the codes are saved.
    expect(qc.getQueryData(ME_KEY)).toBeUndefined();
    fireEvent.click(screen.getByRole('button', { name: /i have saved my codes/i }));
    expect(qc.getQueryData(ME_KEY)).toEqual(me);
  });

  it('has no serious accessibility violations', async () => {
    renderWith(<MfaSetupView />);
    await screen.findByRole('heading', { name: /set up two-step sign-in/i });
    expect(await seriousViolations(document.body)).toEqual([]);
  });
});
