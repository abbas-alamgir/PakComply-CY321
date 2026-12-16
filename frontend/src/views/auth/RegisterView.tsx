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
import { passwordSchema } from './passwordRules';
import ui from '../../styles/ui.module.css';

const FIELDS = ['organisation_name', 'name', 'email', 'password'] as const;

export const RegisterView: React.FC = () => {
  const { t } = useTranslation();
  const setMe = useSetMe();
  const [formError, setFormError] = useState<string | null>(null);
  const schema = useMemo(
    () =>
      z.object({
        organisation_name: z.string().trim().min(2, t('auth.errors.organisation', 'Enter your organisation’s legal name.')),
        name: z.string().trim().min(1, t('auth.errors.name', 'Enter your full name.')),
        email: z.email(t('auth.errors.email', 'Enter a valid email address.')),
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
      const { user } = await authApi.registerOrganisation(values);
      setMe(user);
    } catch (err) {
      setFormError(applyProblem(toProblem(err), setError, FIELDS));
    }
  };

  return (
    <AuthLayout
      wide
      title={t('auth.register.title', 'Register your organisation')}
      description={t(
        'auth.register.description',
        'You will be the first administrator. You can invite your DPO, IT staff and auditors once you are in.',
      )}
      footer={
        <span>
          {t('auth.register.haveAccount', 'Already registered?')}{' '}
          <Link to="/login">{t('auth.login.submit', 'Sign in')}</Link>
        </span>
      }
    >
      <form className={authStyles.form} onSubmit={handleSubmit(onSubmit)} noValidate>
        <FormError message={formError} />
        <TextField
          id="register-org"
          label={t('auth.fields.organisation', 'Organisation name')}
          autoComplete="organization"
          registration={register('organisation_name')}
          error={errors.organisation_name?.message}
        />
        <TextField
          id="register-name"
          label={t('auth.fields.name', 'Your full name')}
          autoComplete="name"
          registration={register('name')}
          error={errors.name?.message}
        />
        <TextField
          id="register-email"
          label={t('auth.fields.email', 'Work email')}
          type="email"
          autoComplete="email"
          registration={register('email')}
          error={errors.email?.message}
        />
        <TextField
          id="register-password"
          label={t('auth.fields.password', 'Password')}
          type="password"
          autoComplete="new-password"
          hint={t('auth.passwordHint', 'At least 12 characters. Avoid common passwords and your name.')}
          registration={register('password')}
          error={errors.password?.message}
        />
        <button type="submit" className={`${ui.primaryButton} ${authStyles.submit}`} disabled={isSubmitting}>
          {isSubmitting ? t('auth.register.submitting', 'Creating account…') : t('auth.register.submit', 'Create account')}
        </button>
      </form>
    </AuthLayout>
  );
};
