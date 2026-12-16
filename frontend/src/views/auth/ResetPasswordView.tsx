import React, { useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { useTranslation } from 'react-i18next';
import { authApi } from '../../api/auth';
import { toProblem } from '../../api/http';
import { AuthLayout } from '../../components/AuthLayout';
import authStyles from '../../components/AuthLayout.module.css';
import { FormError, TextField } from '../../auth/forms';
import { applyProblem } from '../../auth/problem';
import { passwordSchema } from './passwordRules';
import ui from '../../styles/ui.module.css';

export const ResetPasswordView: React.FC = () => {
  const { t } = useTranslation();
  const [params] = useSearchParams();
  const uid = params.get('uid') ?? '';
  const token = params.get('token') ?? '';
  const [done, setDone] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const schema = useMemo(
    () =>
      z
        .object({
          password: passwordSchema(t),
          confirm: z.string(),
        })
        .refine((v) => v.password === v.confirm, {
          path: ['confirm'],
          message: t('auth.errors.passwordMatch', 'The two passwords do not match.'),
        }),
    [t],
  );
  type Values = z.infer<typeof schema>;
  const { register, handleSubmit, setError, formState: { errors, isSubmitting } } = useForm<Values>({
    resolver: zodResolver(schema),
  });

  const onSubmit = async ({ password }: Values) => {
    setFormError(null);
    try {
      await authApi.confirmPasswordReset({ uid, token, password });
      setDone(true);
    } catch (err) {
      setFormError(applyProblem(toProblem(err), setError, ['password'] as const));
    }
  };

  const linkBroken = !uid || !token;

  return (
    <AuthLayout
      title={t('auth.reset.title', 'Choose a new password')}
      footer={<Link to="/login">{t('auth.mfa.back', 'Back to sign in')}</Link>}
    >
      {linkBroken ? (
        <>
          <FormError message={t('auth.reset.badLink', 'This reset link is incomplete. Open the link from your email again, or request a new one.')} />
          <Link to="/forgot-password">{t('auth.reset.requestNew', 'Request a new reset link')}</Link>
        </>
      ) : done ? (
        <>
          <p className={ui.successNotice} role="status">
            {t('auth.reset.done', 'Your password has been changed. Sign in with your new password.')}
          </p>
          <Link to="/login" className={`${ui.primaryButton} ${authStyles.submit}`}>
            {t('auth.login.submit', 'Sign in')}
          </Link>
        </>
      ) : (
        <form className={authStyles.form} onSubmit={handleSubmit(onSubmit)} noValidate>
          <FormError message={formError} />
          <TextField
            id="reset-password"
            label={t('auth.fields.newPassword', 'New password')}
            type="password"
            autoComplete="new-password"
            hint={t('auth.passwordHint', 'At least 12 characters. Avoid common passwords and your name.')}
            registration={register('password')}
            error={errors.password?.message}
          />
          <TextField
            id="reset-confirm"
            label={t('auth.fields.confirmPassword', 'Confirm new password')}
            type="password"
            autoComplete="new-password"
            registration={register('confirm')}
            error={errors.confirm?.message}
          />
          <button type="submit" className={`${ui.primaryButton} ${authStyles.submit}`} disabled={isSubmitting}>
            {t('auth.reset.submit', 'Change password')}
          </button>
        </form>
      )}
    </AuthLayout>
  );
};
