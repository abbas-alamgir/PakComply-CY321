import { http } from './http';
import { Role } from '../types';

export interface Organisation {
  id: string;
  name: string;
  sector: string;
  size: string;
  approx_data_subjects: string;
  onboarded_at: string | null;
  created_at: string;
}

export interface Me {
  id: string;
  email: string;
  name: string;
  role: Role;
  organisation: Organisation | null;
  mfa_enabled: boolean;
  mfa_required: boolean;
  mfa_setup_required: boolean;
}

export type LoginResult = { mfa_required: true } | { mfa_required: false; user: Me };

export interface MfaSetup {
  secret: string;
  otpauth_uri: string;
  qr_svg: string;
}

/** Sets the CSRF cookie. Call before the first unsafe request. */
export const ensureCsrf = () => http.get('/auth/csrf');

export const authApi = {
  /** The signed-in user, or null when nobody is signed in. */
  me: async (): Promise<Me | null> => {
    try {
      return (await http.get<Me>('/auth/me')).data;
    } catch (err) {
      const status = (err as { response?: { status?: number } }).response?.status;
      if (status === 401 || status === 403) return null;
      throw err;
    }
  },
  login: async (email: string, password: string): Promise<LoginResult> => {
    await ensureCsrf();
    return (await http.post<LoginResult>('/auth/login', { email, password })).data;
  },
  verifyMfa: async (payload: { code?: string; recovery_code?: string }): Promise<{ user: Me }> =>
    (await http.post<{ user: Me }>('/auth/mfa/verify', payload)).data,
  logout: async () => {
    await http.post('/auth/logout');
  },
  registerOrganisation: async (payload: {
    organisation_name: string;
    name: string;
    email: string;
    password: string;
  }): Promise<{ user: Me }> => {
    await ensureCsrf();
    return (await http.post<{ user: Me }>('/auth/register-org', payload)).data;
  },
  startMfaSetup: async (): Promise<MfaSetup> => (await http.post<MfaSetup>('/auth/mfa/setup')).data,
  confirmMfaSetup: async (code: string): Promise<{ recovery_codes: string[]; user: Me }> =>
    (await http.post<{ recovery_codes: string[]; user: Me }>('/auth/mfa/confirm', { code })).data,
  requestPasswordReset: async (email: string): Promise<{ detail: string }> => {
    await ensureCsrf();
    return (await http.post<{ detail: string }>('/auth/password/reset', { email })).data;
  },
  confirmPasswordReset: async (payload: { uid: string; token: string; password: string }) => {
    await ensureCsrf();
    return (await http.post<{ detail: string }>('/auth/password/reset/confirm', payload)).data;
  },
  acceptInvite: async (payload: { token: string; name: string; password: string }): Promise<{ user: Me }> => {
    await ensureCsrf();
    return (await http.post<{ user: Me }>('/auth/invite/accept', payload)).data;
  },
};
