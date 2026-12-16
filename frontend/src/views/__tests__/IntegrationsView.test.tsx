import { describe, it, expect, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import axe from 'axe-core';
import { IntegrationsView } from '../IntegrationsView';

const createWrapper = () => {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: {
        retry: false,
      },
    },
  });
  return ({ children }: { children: React.ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
};

describe('IntegrationsView', () => {
  let wrapper: ReturnType<typeof createWrapper>;

  beforeEach(() => {
    wrapper = createWrapper();
  });

  it('renders connectors cards with status badges', async () => {
    render(<IntegrationsView currentRole="admin" />, { wrapper });

    await waitFor(() => {
      expect(screen.getByText('Amazon Web Services')).toBeInTheDocument();
      expect(screen.getByText('Google Workspace')).toBeInTheDocument();
      expect(screen.getByText('Device Agent (osquery)')).toBeInTheDocument();
    });
  });

  it('allows Compliance Lead (admin) to see and click Run Compliance Scan button', async () => {
    render(<IntegrationsView currentRole="admin" />, { wrapper });

    const scanBtn = await screen.findByRole('button', { name: /run compliance scan/i });
    expect(scanBtn).toBeInTheDocument();
    expect(scanBtn).not.toBeDisabled();

    fireEvent.click(scanBtn);

    await waitFor(() => {
      // The confirmation is announced in a live status region (badges also use role="status").
      expect(screen.getByText(/compliance scan complete/i).closest('[role="status"]')).not.toBeNull();
    });
  });

  it('enforces Auditor read-only mode by disabling/hiding scan trigger', async () => {
    render(<IntegrationsView currentRole="auditor" />, { wrapper });

    await waitFor(() => {
      expect(screen.getByText('Amazon Web Services')).toBeInTheDocument();
    });

    expect(screen.queryByRole('button', { name: /run compliance scan/i })).not.toBeInTheDocument();
    expect(screen.getByText(/auditor mode \(read-only\)/i)).toBeInTheDocument();
  });

  it('switches tabs between Automated Checks, Canonical Assets, and Workstation Endpoints', async () => {
    render(<IntegrationsView currentRole="admin" />, { wrapper });

    // Initial tab: Automated Security Checks (Layer 4)
    expect(await screen.findByRole('table', { name: /automated security checks/i })).toBeInTheDocument();
    expect(screen.getAllByText('T-SEC-STORAGE-ENCRYPT').length).toBeGreaterThan(0);

    // Switch to Canonical Assets tab (Layer 3)
    const assetsTab = screen.getByRole('tab', { name: /canonical asset store/i });
    fireEvent.click(assetsTab);

    expect(await screen.findByRole('table', { name: /canonical assets/i })).toBeInTheDocument();

    // Switch to Workstation Endpoints tab
    const devicesTab = screen.getByRole('tab', { name: /workstation endpoints/i });
    fireEvent.click(devicesTab);

    expect(await screen.findByRole('table', { name: /monitored workstation devices/i })).toBeInTheDocument();
  });

  it('passes WCAG 2.2 AA accessibility audit without serious or critical violations', async () => {
    const { container } = render(<IntegrationsView currentRole="admin" />, { wrapper });

    await screen.findByRole('button', { name: /run compliance scan/i });
    const results = await axe.run(container);
    const criticalViolations = results.violations.filter(
      (v) => v.impact === 'critical' || v.impact === 'serious'
    );
    expect(criticalViolations).toEqual([]);
  });
});
