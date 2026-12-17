import { http } from './http';

export type CheckStatus = 'pass' | 'fail' | 'partial' | 'needs_evidence' | 'not_applicable';

export interface DeviceRecord {
  id: string;
  hostname: string;
  os: string;
  os_version: string;
  agent_version: string;
  owner_email: string | null;
  enrolled_at: string | null;
  last_seen: string | null;
  retired_at: string | null;
  disk_encrypted: boolean;
  results: Record<string, CheckStatus>;
}

export interface EnrollCode {
  id: string;
  code: string;
  expires_at: string;
  max_uses: number;
}

export const DEVICE_TESTS = ['T-DEV-DISK-ENC', 'T-DEV-FIREWALL', 'T-DEV-AV', 'T-DEV-PATCH-30', 'T-DEV-SCREENLOCK',
  'T-DEV-STALE'] as const;

export const devicesApi = {
  list: async () => (await http.get<DeviceRecord[]>('/devices')).data,
  createCode: async (max_uses: number) => (await http.post<EnrollCode>('/agent/enroll-code', { max_uses })).data,
  retire: async (id: string) => (await http.post<DeviceRecord>(`/devices/${id}/retire`)).data,
};
