import React, { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { useTranslation } from 'react-i18next';
import { authApi } from '../../api/auth';
import { toProblem } from '../../api/http';
import { useSetMe } from '../../auth/useMe';
import { AuthLayout } from '../../components/AuthLayout';
import authStyles from '../../components/AuthLayout.module.css';
import { FormError, TextField } from '../../auth/forms';
import { applyProblem } from '../../auth/problem';
import ui from '../../styles/ui.module.css';

const PasswordStep: React.FC<{ onMfa: () => void; notice: string | null }> = ({ onMfa, notice }) => {
  const { t } = useTranslation();
  const setMe = useSetMe();
  const [formError, setFormError] = useState<string | null>(notice);
  const schema = useMemo(
    () =>
      z.object({
        email: z.email(t('auth.errors.email', 'Enter a valid email address.')),
        password: z.string().min(1, t('auth.errors.passwordRequired', 'Enter your password.')),
      }),
    [t],
  );
  type Values = z.infer<typeof schema>;
  const { register, handleSubmit, setError, formState: { errors, isSubmitting } } = useForm<Values>({
    resolver: zodResolver(schema),
  });

  const onSubmit = async (values: Values) => {
    setFormError(null);
    try {
      const result = await authApi.login(values.email, values.password);
      if (result.mfa_required) onMfa();
      else setMe(result.user);
    } catch (err) {
      setFormError(applyProblem(toProblem(err), setError, ['email', 'password'] as const));
    }
  };

  return (
    <form className={authStyles.form} onSubmit={handleSubmit(onSubmit)} noValidate>
      <FormError message={formError} />
      <TextField
        id="login-email"
        label={t('auth.fields.email', 'Work email')}
        type="email"
        autoComplete="username"
        registration={register('email')}
        error={errors.email?.message}
      />
      <TextField
        id="login-password"
        label={t('auth.fields.password', 'Password')}
        type="password"
        autoComplete="current-password"
        registration={register('password')}
        error={errors.password?.message}
      />
      <button type="submit" className={`${ui.primaryButton} ${authStyles.submit}`} disabled={isSubmitting}>
        {isSubmitting ? t('auth.login.submitting', 'Signing in…') : t('auth.login.submit', 'Sign in')}
      </button>
      <Link to="/forgot-password">{t('auth.login.forgot', 'Forgot your password?')}</Link>
    </form>
  );
};

const MfaStep: React.FC<{ onBack: (notice?: string) => void }> = ({ onBack }) => {
  const { t } = useTranslation();
  const setMe = useSetMe();
  const [useRecovery, setUseRecovery] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const schema = useMemo(
    () =>
      z.object({
        code: useRecovery
          ? z.string().trim().min(8, t('auth.errors.recoveryCode', 'Enter one of your recovery codes.'))
          : z.string().trim().regex(/^\d{6}$/, t('auth.errors.totp', 'Enter the 6-digit code from your authenticator app.')),
      }),
    [t, useRecovery],
  );
  type Values = z.infer<typeof schema>;
  const { register, handleSubmit, reset, formState: { errors, isSubmitting } } = useForm<Values>({
    resolver: zodResolver(schema),
  });

  const onSubmit = async ({ code }: Values) => {
    setFormError(null);
    try {
      const { user } = await authApi.verifyMfa(useRecovery ? { recovery_code: code } : { code });
      setMe(user);
    } catch (err) {
      const problem = toProblem(err);
      if (problem.code === 'mfa_expired') {
        // The half-finished sign-in expired or was locked out: start again.
        onBack(problem.message);
        return;
      }
      setFormError(problem.message);
    }
  };

  const toggle = () => {
    setUseRecovery((v) => !v);
    setFormError(null);
    reset({ code: '' });
  };

  return (
    <form className={authStyles.form} onSubmit={handleSubmit(onSubmit)} noValidate>
      <FormError message={formError} />
      <TextField
        key={useRecovery ? 'recovery' : 'totp'}
        id="login-mfa-code"
        label={useRecovery ? t('auth.fields.recoveryCode', 'Recovery code') : t('auth.fields.totp', 'Authentication code')}
        autoComplete="one-time-code"
        inputMode={useRecovery ? 'text' : 'numeric'}
        autoFocus
        registration={register('code')}
        error={errors.code?.message}
      />
      <button type="submit" className={`${ui.primaryButton} ${authStyles.submit}`} disabled={isSubmitting}>
        {t('auth.mfa.verify', 'Verify and sign in')}
      </button>
      <button type="button" className={`${ui.secondaryButton} ${ui.compact}`} onClick={toggle}>
        {useRecovery
          ? t('auth.mfa.useApp', 'Use my authenticator app instead')
          : t('auth.mfa.useRecovery', 'Use a recovery code instead')}
      </button>
    </form>
  );
};

export const LoginView: React.FC = () => {
  const { t } = useTranslation();
  const [step, setStep] = useState<'password' | 'mfa'>('password');
  const [notice, setNotice] = useState<string | null>(null);
  const backToPassword = (message?: string) => {
    setNotice(message ?? null);
    setStep('password');
  };

  return (
    <AuthLayout
      title={step === 'password' ? t('auth.login.title', 'Sign in to PakComply') : t('auth.mfa.title', 'Confirm it’s you')}
      description={
        step === 'password'
          ? t('auth.login.description', 'Use the email address your organisation registered with.')
          : t('auth.mfa.description', 'Open your authenticator app and enter the current code for PakComply.')
      }
      footer={
        step === 'password' ? (
          <span>
            {t('auth.login.noAccount', 'New to PakComply?')}{' '}
            <Link to="/register">{t('auth.login.register', 'Register your organisation')}</Link>
            {' · '}
            <a href="/privacy.html">{t('auth.login.privacy', 'Privacy notice')}</a>
          </span>
        ) : (
          <button type="button" className={`${ui.secondaryButton} ${ui.compact}`} onClick={() => backToPassword()}>
            {t('auth.mfa.back', 'Back to sign in')}
          </button>
        )
      }
    >
      {step === 'password' ? (
        <PasswordStep onMfa={() => setStep('mfa')} notice={notice} />
      ) : (
        <MfaStep onBack={backToPassword} />
      )}
    </AuthLayout>
  );
};
