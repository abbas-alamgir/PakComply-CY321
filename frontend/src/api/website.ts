import { http } from './http';
import type { CheckStatus } from './devices';

export interface PageCheck {
  status: CheckStatus;
  message: string;
  [key: string]: unknown;
}

export interface ScannedPage {
  url: string;
  final_url?: string;
  error?: string;
  checks?: Record<string, PageCheck>;
  policy_url?: string;
  policy_analysis?: string;
}

export interface WebsiteScan {
  id: string;
  urls: string[];
  status: 'running' | 'done' | 'failed';
  started_at: string;
  finished_at: string | null;
  child_directed: boolean;
  result_json: { pages?: ScannedPage[] };
}

export const WEB_TESTS = ['T-WEB-HTTPS', 'T-WEB-POLICY-LINK', 'T-WEB-CONSENT-BANNER', 'T-WEB-TRACKERS-PRECONSENT',
  'T-WEB-PRETICKED', 'T-WEB-CONTACT'] as const;

export const websiteApi = {
  list: async () => (await http.get<WebsiteScan[]>('/website/scans')).data,
  scan: async (urls: string[], child_directed: boolean) =>
    (await http.post<WebsiteScan>('/website/scan', { urls, child_directed })).data,
};
