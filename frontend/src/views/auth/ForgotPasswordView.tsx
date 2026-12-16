import React, { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { useTranslation } from 'react-i18next';
import { authApi } from '../../api/auth';
import { toProblem } from '../../api/http';
import { AuthLayout } from '../../components/AuthLayout';
import authStyles from '../../components/AuthLayout.module.css';
import { FormError, TextField } from '../../auth/forms';
import ui from '../../styles/ui.module.css';

export const ForgotPasswordView: React.FC = () => {
  const { t } = useTranslation();
  const [sentTo, setSentTo] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const schema = useMemo(
    () => z.object({ email: z.email(t('auth.errors.email', 'Enter a valid email address.')) }),
    [t],
  );
  type Values = z.infer<typeof schema>;
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<Values>({
    resolver: zodResolver(schema),
  });

  const onSubmit = async ({ email }: Values) => {
    setFormError(null);
    try {
      await authApi.requestPasswordReset(email);
      setSentTo(email);
    } catch (err) {
      setFormError(toProblem(err).message);
    }
  };

  return (
    <AuthLayout
      title={t('auth.forgot.title', 'Reset your password')}
      description={
        sentTo
          ? undefined
          : t('auth.forgot.description', 'Enter your work email. If it has a PakComply account, we will send a reset link.')
      }
      footer={<Link to="/login">{t('auth.mfa.back', 'Back to sign in')}</Link>}
    >
      {sentTo ? (
        <p className={ui.successNotice} role="status">
          {t('auth.forgot.sent', 'If {{email}} has an account, a reset link is on its way. The link works for one hour.', {
            email: sentTo,
          })}
        </p>
      ) : (
        <form className={authStyles.form} onSubmit={handleSubmit(onSubmit)} noValidate>
          <FormError message={formError} />
          <TextField
            id="forgot-email"
            label={t('auth.fields.email', 'Work email')}
            type="email"
            autoComplete="email"
            registration={register('email')}
            error={errors.email?.message}
          />
          <button type="submit" className={`${ui.primaryButton} ${authStyles.submit}`} disabled={isSubmitting}>
            {t('auth.forgot.submit', 'Send reset link')}
          </button>
        </form>
      )}
    </AuthLayout>
  );
};
