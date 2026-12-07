/**
 * PakComply Core Data Models (TypeScript strict types)
 * Synchronized with Django Backend Models (Part 6 & Layers 1-4)
 */

export type Role =
  | 'admin'       // Compliance Lead
  | 'dpo'         // Data Protection Officer
  | 'engineer'    // IT Staff (Engineer / Viewer)
  | 'employee'    // Employee / Staff
  | 'auditor'     // External Auditor (Read-Only)
  | 'reviewer'    // Legacy alias for auditor
  | 'viewer';     // Legacy alias for engineer

export type ComplianceArea =
  | 'processing'
  | 'policy'
  | 'consent'
  | 'retention'
  | 'security'
  | 'rights'
  | 'breach'
  | 'transfer'
  | 'children'
  | 'exemptions'
  | 'governance';

export type Severity = 'high' | 'medium' | 'low';

export type RequirementStatus = 'met' | 'partial' | 'gap' | 'not_assessed';

export type AnswerValue = 'yes' | 'partial' | 'no' | 'na';

export type TestResultStatus = 'pass' | 'fail' | 'needs_data' | 'not_applicable' | 'snoozed';

export type TestKind = 'config' | 'data_model' | 'clock' | 'document' | 'attestation';

export interface Organization {
  id: string;
  name: string;
  sector?: string;
  registrationNumber?: string;
  dataProtectionOfficer?: string;
  // Statutory onboarding scoping flags
  role?: 'controller' | 'processor' | 'both';
  significant_flag?: boolean;
  handles_children?: boolean;
  handles_sensitive?: boolean;
  handles_critical?: boolean;
  sends_data_abroad?: boolean;
  uses_automated_decisions?: boolean;
  processes_biometric_data?: boolean;
  hosting_region?: string;
}

export type Tenant = Organization;

export interface User {
  id: string;
  name: string;
  email: string;
  role: Role;
  tenantId?: string;
  mfaEnabled?: boolean;
  status?: 'active' | 'inactive' | 'suspended';
}

export interface Framework {
  id: string;
  name: string;
  code?: string;
  version: string;
  status: 'draft' | 'enacted' | 'advisory';
  updatedAt: string;
  sourceUrl?: string;
  effectiveDate?: string;
}

export interface Requirement {
  id: string;
  frameworkId: string;
  ref?: string;
  section?: string;
  clause: string;
  title: string;
  text: string;
  summary?: string;
  severity: Severity;
  area: ComplianceArea;
  status: RequirementStatus;
  legalReference?: string;
  appliesTo?: 'controller' | 'processor' | 'both';
  conditionExpr?: string;
  deadlineSpec?: string;
  penaltySpec?: string;
  commissionDefined?: boolean;
}

export interface Answer {
  id?: string;
  assessmentId?: string;
  requirementId: string;
  value: AnswerValue;
  note?: string;
  updatedAt?: string;
}

export interface Assessment {
  id: string;
  organizationId: string;
  frameworkId: string;
  status: 'in_progress' | 'completed';
  updatedAt: string;
  disclaimer: string;
  answersCount: number;
  totalRequirements: number;
  scorePercentage: number;
}

export interface Gap {
  id: string;
  requirementId: string;
  clause?: string;
  title?: string;
  severity: Severity;
  status: 'open' | 'in_progress' | 'resolved';
  recommendation: string;
  ownerId: string;
  ownerName?: string;
  dueDate: string;
}

export interface Task {
  id: string;
  sourceType?: string;
  sourceId?: string;
  gapId?: string;
  title: string;
  description?: string;
  status: 'todo' | 'in_progress' | 'done';
  priority: Severity;
  dueDate?: string;
  dueAt?: string;
  assigneeName?: string;
  externalTicketRef?: string;
}

export interface Evidence {
  id: string;
  controlId?: string;
  fileName: string;
  fileSize: number;
  mimeType: string;
  source?: 'auto' | 'upload';
  hash?: string;
  linkedRequirementIds?: string[];
  expiresAt?: string;
  version?: string;
  uploadedBy?: string;
  uploadedAt?: string;
  capturedAt?: string;
  retentionUntil?: string;
}

export interface ProcessingActivity {
  id: string;
  name?: string;
  dataType?: string;
  purpose: string;
  legalBasis?: string;
  consentBasis?: string;
  retentionPeriod: string;
  storageLocation?: string;
  vendors?: string[];
}

export interface Report {
  id: string;
  title: string;
  generatedAt: string;
  generatedBy: string;
  disclaimer: string;
  scorePercentage: number;
  metCount: number;
  partialCount: number;
  gapCount: number;
  notAssessedCount: number;
}

export interface AuditLogEntry {
  id: string;
  timestamp: string;
  actorId: string;
  actorName: string;
  action: string;
  targetType: string;
  targetId: string;
  details: string;
}

// -----------------------------------------------------------------------------
// Layers 1 - 4: Connectors, Normalizer, Resource Store, Test Engine Types
// -----------------------------------------------------------------------------

export interface Integration {
  id: string;
  type: 'aws' | 'gcp' | 'azure' | 'google_workspace' | 'entra_id' | 'okta' | 'device_agent' | 'db_scanner';
  typeDisplay?: string;
  status: 'active' | 'inactive' | 'error' | 'pending';
  credentialRef: string;
  scopes: string[];
  lastSyncAt?: string;
  lastError?: string;
  resourcesCount?: number;
}

export interface Resource {
  id: string;
  type: 'cloud_account' | 'storage' | 'database' | 'vm' | 'user_account' | 'device' | 'repo' | 'vendor_app';
  externalId: string;
  name: string;
  ownerUserId?: string;
  region?: string;
  tags: Record<string, any>;
  stateJson: Record<string, any>;
  firstSeen: string;
  lastSeen: string;
  snapshotsCount?: number;
}

export interface Device {
  id: string;
  hostname: string;
  serialNumber?: string;
  os: string;
  osVersion: string;
  diskEncrypted: boolean;
  screenLock: boolean;
  agentLastCheck?: string;
  personName?: string;
}

export interface DataStore {
  id: string;
  name: string;
  region: string;
  inPakistan: boolean;
  encryptedAtRest: boolean;
  classificationStatus: 'unclassified' | 'ordinary' | 'sensitive' | 'critical';
}

export interface TestDefinition {
  id: string;
  code: string;
  name: string;
  kind: TestKind;
  targetType: string;
  schedule: string;
  severity: Severity;
  remediationText: string;
  version: string;
}

export interface TestResult {
  id: string;
  testCode: string;
  testName: string;
  resourceId?: string;
  status: TestResultStatus;
  evaluatedAt: string;
  detailJson: Record<string, any>;
  snapshotId?: string;
  frameworkVersion?: string;
}

export interface ScanSummary {
  evaluated: number;
  pass: number;
  fail: number;
  needs_data: number;
  not_applicable: number;
  tasks_created: number;
}

export const MANDATORY_LEGAL_DISCLAIMER =
  'Assessed against the 2023 draft bill. Not legal advice or certification.';
