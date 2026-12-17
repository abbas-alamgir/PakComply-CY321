import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { useTranslation } from 'react-i18next';
import { complianceApi, Scope, ScopeInput } from '../api/compliance';
import { toProblem } from '../api/http';
import { Role } from '../types';
import { ME_KEY } from '../auth/useMe';
import { PageHeader } from '../components/PageHeader';
import { DisclaimerNotice } from '../components/DisclaimerNotice';
import { ErrorState } from '../components/ErrorState';
import { TableSkeleton } from '../components/Skeleton';
import { FormError } from '../auth/forms';
import ui from '../styles/ui.module.css';
import styles from './OnboardingView.module.css';

const yesNo = z.enum(['yes', 'no']);
const schema = z.object({
  pakistan_presence: z.enum(['established', 'foreign_targeting', 'none']),
  role: z.enum(['controller', 'processor', 'both']),
  handles_children: yesNo,
  handles_sensitive: yesNo,
  handles_critical: yesNo,
  sends_data_abroad: yesNo,
  uses_automated_decisions: yesNo,
  significant_flag: yesNo,
  approx_data_subjects: z.enum(['<1k', '1k-10k', '10k-100k', '>100k']),
  personal_use_only: yesNo,
});
type Values = z.infer<typeof schema>;

const FLAG_QUESTIONS = [
  'handles_children',
  'handles_sensitive',
  'handles_critical',
  'sends_data_abroad',
  'uses_automated_decisions',
  'significant_flag',
] as const;

const toForm = (s: Scope): Partial<Values> => ({
  pakistan_presence: s.pakistan_presence,
  role: s.role,
  handles_children: s.handles_children ? 'yes' : 'no',
  handles_sensitive: s.handles_sensitive ? 'yes' : 'no',
  handles_critical: s.handles_critical ? 'yes' : 'no',
  sends_data_abroad: s.sends_data_abroad ? 'yes' : 'no',
  uses_automated_decisions: s.uses_automated_decisions ? 'yes' : 'no',
  significant_flag: s.significant_flag ? 'yes' : 'no',
  approx_data_subjects: s.approx_data_subjects || undefined,
  personal_use_only: s.personal_use_only ? 'yes' : 'no',
});

const toInput = (v: Values, current: Scope): ScopeInput => ({
  pakistan_presence: v.pakistan_presence,
  role: v.role,
  handles_children: v.handles_children === 'yes',
  handles_sensitive: v.handles_sensitive === 'yes',
  handles_critical: v.handles_critical === 'yes',
  sends_data_abroad: v.sends_data_abroad === 'yes',
  uses_automated_decisions: v.uses_automated_decisions === 'yes',
  significant_flag: v.significant_flag === 'yes',
  approx_data_subjects: v.approx_data_subjects,
  personal_use_only: v.personal_use_only === 'yes',
  // Not asked during onboarding; kept as it is.
  processes_biometric_data: current.processes_biometric_data,
});

interface OnboardingViewProps {
  currentRole: Role;
}

export const OnboardingView: React.FC<OnboardingViewProps> = ({ currentRole }) => {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const canEdit = currentRole === 'admin' || currentRole === 'dpo';
  const [formError, setFormError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  const scopeQuery = useQuery({ queryKey: ['scope'], queryFn: complianceApi.getScope });
  const rulesQuery = useQuery({
    queryKey: ['applicable-rules'],
    queryFn: complianceApi.getApplicableRules,
    enabled: Boolean(scopeQuery.data?.onboarded_at),
  });

  const { register, handleSubmit, reset, formState: { errors, isSubmitting } } = useForm<Values>({
    resolver: zodResolver(schema),
  });

  useEffect(() => {
    if (scopeQuery.data) reset(toForm(scopeQuery.data));
  }, [scopeQuery.data, reset]);

  const save = useMutation({
    mutationFn: (values: Values) => complianceApi.saveScope(toInput(values, scopeQuery.data as Scope)),
    onSuccess: (scope) => {
      queryClient.setQueryData(['scope'], scope);
      queryClient.invalidateQueries({ queryKey: ['applicable-rules'] });
      queryClient.invalidateQueries({ queryKey: ['questionnaire'] });
      queryClient.invalidateQueries({ queryKey: ['rules'] });
      queryClient.invalidateQueries({ queryKey: ME_KEY });
      setSaved(true);
    },
    onError: (err) => setFormError(toProblem(err).message),
  });

  const onSubmit = async (values: Values) => {
    setFormError(null);
    setSaved(false);
    await save.mutateAsync(values).catch(() => undefined);
  };

  if (scopeQuery.isPending) {
    return (
      <div className={ui.page}>
        <TableSkeleton rows={6} />
      </div>
    );
  }
  if (scopeQuery.isError) {
    const problem = toProblem(scopeQuery.error);
    return (
      <div className={ui.page}>
        <ErrorState
          message={problem.status === 403 ? t('onboarding.noAccess', 'Your role cannot view the scoping answers.') : problem.message}
          onRetry={problem.status === 403 ? undefined : () => scopeQuery.refetch()}
        />
      </div>
    );
  }

  const yesNoGroup = (name: (typeof FLAG_QUESTIONS)[number] | 'personal_use_only') => (
    <fieldset className={ui.fieldset} disabled={!canEdit} aria-describedby={`${name}-hint`}>
      <legend className={ui.legend}>{t(`onboarding.q.${name}`)}</legend>
      <span id={`${name}-hint`} className={ui.fieldHint}>
        {t(`onboarding.hint.${name}`)}
      </span>
      <div className={ui.choices}>
        {(['yes', 'no'] as const).map((v) => (
          <label key={v} className={ui.choice}>
            <input type="radio" value={v} className={ui.choiceInput} {...register(name)} />
            {t(`onboarding.${v}`)}
          </label>
        ))}
      </div>
      {errors[name] && <span className={ui.fieldError}>{t('onboarding.required')}</span>}
    </fieldset>
  );

  const applicable = rulesQuery.data;

  return (
    <div className={ui.page}>
      <PageHeader
        title={t('onboarding.title', 'Scope your organisation')}
        description={t(
          'onboarding.description',
          'Your answers decide which rules of the draft Bill apply to you, and which questionnaire questions you see.',
        )}
      />
      <DisclaimerNotice />

      {!canEdit && (
        <p className={ui.quietNotice} role="note">
          {t('onboarding.readOnly', 'Only an administrator or DPO can change these answers.')}
        </p>
      )}

      <form className={styles.form} onSubmit={handleSubmit(onSubmit)} noValidate>
        <FormError message={formError} />

        <section className={styles.card} aria-labelledby="onboarding-who">
          <h2 id="onboarding-who" className={styles.cardTitle}>
            {t('onboarding.sections.who', 'Who you are')}
          </h2>

          <fieldset className={ui.fieldset} disabled={!canEdit}>
            <legend className={ui.legend}>{t('onboarding.q.pakistan_presence')}</legend>
            <div className={ui.choicesStacked}>
              {(['established', 'foreign_targeting', 'none'] as const).map((v) => (
                <label key={v} className={ui.choice}>
                  <input type="radio" value={v} className={ui.choiceInput} {...register('pakistan_presence')} />
                  <span className={ui.choiceText}>
                    {t(`onboarding.presence.${v}`)}
                    <span className={ui.choiceHint}>{t(`onboarding.presenceHint.${v}`)}</span>
                  </span>
                </label>
              ))}
            </div>
            {errors.pakistan_presence && <span className={ui.fieldError}>{t('onboarding.required')}</span>}
          </fieldset>

          <fieldset className={ui.fieldset} disabled={!canEdit}>
            <legend className={ui.legend}>{t('onboarding.q.role')}</legend>
            <div className={ui.choicesStacked}>
              {(['controller', 'processor', 'both'] as const).map((v) => (
                <label key={v} className={ui.choice}>
                  <input type="radio" value={v} className={ui.choiceInput} {...register('role')} />
                  <span className={ui.choiceText}>
                    {t(`onboarding.roles.${v}`)}
                    <span className={ui.choiceHint}>{t(`onboarding.roleHint.${v}`)}</span>
                  </span>
                </label>
              ))}
            </div>
            {errors.role && <span className={ui.fieldError}>{t('onboarding.required')}</span>}
          </fieldset>

          {yesNoGroup('personal_use_only')}
        </section>

        <section className={styles.card} aria-labelledby="onboarding-data">
          <h2 id="onboarding-data" className={styles.cardTitle}>
            {t('onboarding.sections.data', 'The data you handle')}
          </h2>
          {FLAG_QUESTIONS.map((name) => (
            <React.Fragment key={name}>{yesNoGroup(name)}</React.Fragment>
          ))}

          <fieldset className={ui.fieldset} disabled={!canEdit}>
            <legend className={ui.legend}>{t('onboarding.q.approx_data_subjects')}</legend>
            <div className={ui.choices}>
              {(['<1k', '1k-10k', '10k-100k', '>100k'] as const).map((v) => (
                <label key={v} className={ui.choice}>
                  <input type="radio" value={v} className={ui.choiceInput} {...register('approx_data_subjects')} />
                  {t(`onboarding.subjects.${v}`)}
                </label>
              ))}
            </div>
            {errors.approx_data_subjects && <span className={ui.fieldError}>{t('onboarding.required')}</span>}
          </fieldset>
        </section>

        {canEdit && (
          <div className={styles.actions}>
            <button type="submit" className={ui.primaryButton} disabled={isSubmitting}>
              {isSubmitting ? t('onboarding.saving', 'Saving…') : t('onboarding.save', 'Save scope')}
            </button>
            {saved && (
              <span className={ui.successNotice} role="status">
                {t('onboarding.saved', 'Scope saved. The applicable rules below are updated.')}
              </span>
            )}
          </div>
        )}
      </form>

      {applicable && (
        <section className={styles.card} aria-labelledby="onboarding-result" aria-live="polite">
          <h2 id="onboarding-result" className={styles.cardTitle}>
            {t('onboarding.result.title', 'Rules that apply to you')}
          </h2>
          {applicable.in_scope ? (
            <>
              <p className={styles.resultLead}>
                {t('onboarding.result.count', '{{count}} of {{total}} rules apply to your organisation.', {
                  count: applicable.applicable_count,
                  total: applicable.total_rules,
                })}
              </p>
              <ul className={styles.areaList}>
                {applicable.by_area.map((a) => (
                  <li key={a.area} className={styles.areaItem}>
                    <span>{t(`area.${a.area}`, a.label)}</span>
                    <span className={styles.areaCount}>{a.count}</span>
                  </li>
                ))}
              </ul>
              <div className={styles.actions}>
                <Link to="/questionnaire" className={ui.primaryButton}>
                  {t('onboarding.result.toQuestionnaire', 'Go to the questionnaire')}
                </Link>
                <Link to="/rulebook" className={ui.secondaryButton}>
                  {t('onboarding.result.toRulebook', 'See the rules')}
                </Link>
              </div>
            </>
          ) : (
            <p className={ui.quietNotice} role="note">
              {applicable.out_of_scope_reason === 'personal_use_only'
                ? t('onboarding.result.household', 'The Bill does not apply to purely personal or household use (s.34). There is nothing to assess.')
                : t('onboarding.result.noLink', 'The Bill applies only to organisations in Pakistan, or serving or profiling people there (s.3). There is nothing to assess.')}
            </p>
          )}
        </section>
      )}
    </div>
  );
};
