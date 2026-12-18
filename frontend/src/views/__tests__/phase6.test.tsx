import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { http, HttpResponse } from 'msw';
import axe from 'axe-core';
import { server } from '../../mocks/server';
import type { DeviceRecord } from '../../api/devices';
import type { WebsiteScan } from '../../api/website';
import { DevicesView } from '../DevicesView';
import { WebsiteView } from '../WebsiteView';

const API = '/api/v1';
const csrf = http.get(`${API}/auth/csrf`, () => new HttpResponse(null, { status: 204 }));
const renderWith = (ui: React.ReactElement) => {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={queryClient}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>);
};
const seriousViolations = async (container: HTMLElement) =>
  (await axe.run(container)).violations.filter((v) => v.impact === 'critical' || v.impact === 'serious');

const device: DeviceRecord = {
  id: 'd1', hostname: 'FIELD-PC-01', os: 'Windows', os_version: '10.0.22631', agent_version: '1.0.0',
  owner_email: 'ali@example.pk', enrolled_at: '2026-12-01T00:00:00Z', last_seen: '2026-12-17T10:00:00Z',
  retired_at: null, disk_encrypted: false, results: { 'T-DEV-DISK-ENC': 'fail', 'T-DEV-FIREWALL': 'pass' },
};
const scan: WebsiteScan = {
  id: 's1', urls: ['http://shop.example.pk'], status: 'done', started_at: '2026-12-17T10:00:00Z',
  finished_at: '2026-12-17T10:00:05Z', child_directed: false,
  result_json: { pages: [{ url: 'http://shop.example.pk', checks: {
    'T-WEB-HTTPS': { status: 'fail', message: 'HTTPS problems: plain HTTP is served without a redirect to HTTPS.' },
    'T-WEB-POLICY-LINK': { status: 'pass', message: 'A privacy policy link was found.' },
  } }] },
};

describe('DevicesView', () => {
  it('creates an enrolment code and shows device results accessibly', async () => {
    let body: unknown = null;
    server.use(csrf, http.get(`${API}/devices`, () => HttpResponse.json([device])),
      http.post(`${API}/agent/enroll-code`, async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({ id: 'c1', code: 'ABCD-EFGH-JKLM', expires_at: '2026-12-18T10:00:00Z', max_uses: 3 }, { status: 201 });
      }));
    const { container } = renderWith(<DevicesView currentRole="engineer" />);
    expect(await screen.findByText('FIELD-PC-01')).toBeInTheDocument();
    expect(screen.getByText('Fail')).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Number of computers'), { target: { value: '3' } });
    fireEvent.click(screen.getByRole('button', { name: 'Create enrolment code' }));
    expect(await screen.findByText('ABCD-EFGH-JKLM')).toBeInTheDocument();
    expect(body).toEqual({ max_uses: 3 });
    expect(await seriousViolations(container)).toEqual([]);
  });

  it('retires a device after confirmation', async () => {
    let retired = false;
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    server.use(csrf, http.get(`${API}/devices`, () => HttpResponse.json([device])),
      http.post(`${API}/devices/d1/retire`, () => { retired = true; return HttpResponse.json({ ...device, retired_at: 'now' }); }));
    renderWith(<DevicesView currentRole="admin" />);
    fireEvent.click(await screen.findByRole('button', { name: 'Retire FIELD-PC-01' }));
    await waitFor(() => expect(retired).toBe(true));
  });

  it('auditors read without enrolment or retire controls', async () => {
    server.use(http.get(`${API}/devices`, () => HttpResponse.json([device])));
    renderWith(<DevicesView currentRole="auditor" />);
    expect(await screen.findByText('FIELD-PC-01')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Create enrolment code' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Retire/ })).not.toBeInTheDocument();
  });
});

describe('WebsiteView', () => {
  it('scans the entered addresses and shows each check accessibly', async () => {
    let body: unknown = null;
    server.use(csrf, http.get(`${API}/website/scans`, () => HttpResponse.json([scan])),
      http.post(`${API}/website/scan`, async ({ request }) => { body = await request.json(); return HttpResponse.json(scan, { status: 201 }); }));
    const { container } = renderWith(<WebsiteView currentRole="dpo" />);
    expect(await screen.findByText(/plain HTTP is served/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Web addresses (one per line, up to 5)'), { target: { value: 'shop.example.pk\nblog.example.pk' } });
    fireEvent.click(screen.getByLabelText('This site is aimed at children'));
    fireEvent.click(screen.getByRole('button', { name: 'Scan now' }));
    await waitFor(() => expect(body).toEqual({ urls: ['shop.example.pk', 'blog.example.pk'], child_directed: true }));
    expect(await seriousViolations(container)).toEqual([]);
  });

  it('asks for an address before scanning', async () => {
    server.use(http.get(`${API}/website/scans`, () => HttpResponse.json([])));
    renderWith(<WebsiteView currentRole="admin" />);
    fireEvent.click(await screen.findByRole('button', { name: 'Scan now' }));
    expect(await screen.findByText('Enter at least one web address.')).toBeInTheDocument();
  });

  it('auditors cannot scan', async () => {
    server.use(http.get(`${API}/website/scans`, () => HttpResponse.json([scan])));
    renderWith(<WebsiteView currentRole="auditor" />);
    expect(await screen.findByText(/plain HTTP is served/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Scan now' })).not.toBeInTheDocument();
  });
});
