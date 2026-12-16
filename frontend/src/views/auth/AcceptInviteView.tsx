import React, { useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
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
import { passwordSchema } from './passwordRules';
import ui from '../../styles/ui.module.css';

export const AcceptInviteView: React.FC = () => {
  const { t } = useTranslation();
  const setMe = useSetMe();
  const [params] = useSearchParams();
  const token = params.get('token') ?? '';
  const [formError, setFormError] = useState<string | null>(null);
  const schema = useMemo(
    () =>
      z.object({
        name: z.string().trim().min(1, t('auth.errors.name', 'Enter your full name.')),
        password: passwordSchema(t),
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
      const { user } = await authApi.acceptInvite({ token, ...values });
      setMe(user);
    } catch (err) {
      setFormError(applyProblem(toProblem(err), setError, ['name', 'password'] as const));
    }
  };

  return (
    <AuthLayout
      title={t('auth.invite.title', 'Join your organisation on PakComply')}
      description={t('auth.invite.description', 'Set your name and a password to accept the invitation.')}
      footer={<Link to="/login">{t('auth.invite.haveAccount', 'Already have an account? Sign in')}</Link>}
    >
      {!token ? (
        <FormError message={t('auth.invite.badLink', 'This invitation link is incomplete. Open the link from your email again, or ask your administrator to send a new invitation.')} />
      ) : (
        <form className={authStyles.form} onSubmit={handleSubmit(onSubmit)} noValidate>
          <FormError message={formError} />
          <TextField
            id="invite-name"
            label={t('auth.fields.name', 'Your full name')}
            autoComplete="name"
            registration={register('name')}
            error={errors.name?.message}
          />
          <TextField
            id="invite-password"
            label={t('auth.fields.password', 'Password')}
            type="password"
            autoComplete="new-password"
            hint={t('auth.passwordHint', 'At least 12 characters. Avoid common passwords and your name.')}
            registration={register('password')}
            error={errors.password?.message}
          />
          <button type="submit" className={`${ui.primaryButton} ${authStyles.submit}`} disabled={isSubmitting}>
            {t('auth.invite.submit', 'Accept invitation')}
          </button>
        </form>
      )}
    </AuthLayout>
  );
};
