import React from 'react';
import { useTranslation } from 'react-i18next';
import { ResultStatus } from '../api/compliance';
import { RequirementStatus } from '../types';
import { StatusBadge } from './StatusBadge';

/** Test-result status -> the status colour and shape it is drawn with. */
const SHAPE: Record<Exclude<ResultStatus, ''>, RequirementStatus> = {
  pass: 'met',
  partial: 'partial',
  needs_evidence: 'partial',
  fail: 'gap',
  not_applicable: 'not_assessed',
  pending_commission: 'not_assessed',
};

const FALLBACK: Record<Exclude<ResultStatus, ''>, string> = {
  pass: 'Pass',
  partial: 'Partial',
  needs_evidence: 'Needs evidence',
  fail: 'Fail',
  not_applicable: 'Not applicable',
  pending_commission: 'Pending Commission',
};

/** A TestResult status (pass, fail, needs evidence...) with the matching status colour and icon. */
export const ResultBadge: React.FC<{ status: ResultStatus }> = ({ status }) => {
  const { t } = useTranslation();
  if (!status) return null;
  return <StatusBadge status={SHAPE[status]} label={t(`result.${status}`, FALLBACK[status])} />;
};
