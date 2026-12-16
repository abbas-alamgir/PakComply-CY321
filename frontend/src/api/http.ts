import axios, { AxiosError } from 'axios';

/**
 * Client for the Django API (/api/v1). Sends the session cookie and, on
 * unsafe methods, the CSRF token from the `csrftoken` cookie.
 */
export const http = axios.create({
  baseURL: '/api/v1',
  withCredentials: true,
  xsrfCookieName: 'csrftoken',
  xsrfHeaderName: 'X-CSRFToken',
  headers: { 'Content-Type': 'application/json' },
});

export interface ApiErrorBody {
  error: { code: string; message: string; fields: Record<string, string[]> };
}

export interface ApiProblem {
  status: number;
  code: string;
  message: string;
  fields: Record<string, string[]>;
}

/** Turn any request failure into the API's error shape, with a readable message. */
export function toProblem(err: unknown, fallback = 'Something went wrong. Try again.'): ApiProblem {
  const axiosErr = err as AxiosError<ApiErrorBody>;
  const body = axiosErr?.response?.data?.error;
  if (body) {
    return { status: axiosErr.response?.status ?? 0, code: body.code, message: body.message, fields: body.fields ?? {} };
  }
  if (axiosErr?.response) {
    return { status: axiosErr.response.status, code: 'error', message: fallback, fields: {} };
  }
  return { status: 0, code: 'network', message: 'Cannot reach the PakComply server. Check your connection and try again.', fields: {} };
}
