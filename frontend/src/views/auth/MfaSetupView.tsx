import React, { useMemo, useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { useTranslation } from 'react-i18next';
import { authApi, Me, MfaSetup } from '../../api/auth';
import { toProblem } from '../../api/http';
import { useSetMe } from '../../auth/useMe';
import { AuthLayout } from '../../components/AuthLayout';
import authStyles from '../../components/AuthLayout.module.css';
import { FormError, TextField } from '../../auth/forms';
import ui from '../../styles/ui.module.css';
import styles from './MfaSetupView.module.css';

interface MfaSetupViewProps {
  /** Shown when the role requires MFA and the user has not set it up yet. */
  required?: boolean;
  onSignOut?: () => void;
}

export const MfaSetupView: React.FC<MfaSetupViewProps> = ({ required = false, onSignOut }) => {
  const { t } = useTranslation();
  const setMe = useSetMe();
  const [setup, setSetup] = useState<MfaSetup | null>(null);
  const [starting, setStarting] = useState(false);
  const [result, setResult] = useState<{ codes: string[]; user: Me } | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const schema = useMemo(
    () =>
      z.object({
        code: z.string().trim().regex(/^\d{6}$/, t('auth.errors.totp', 'Enter the 6-digit code from your authenticator app.')),
      }),
    [t],
  );
  type Values = z.infer<typeof schema>;
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<Values>({
    resolver: zodResolver(schema),
  });

  const start = async () => {
    setStarting(true);
    setFormError(null);
    try {
      setSetup(await authApi.startMfaSetup());
    } catch (err) {
      setFormError(toProblem(err).message);
    } finally {
      setStarting(false);
    }
  };

  const onSubmit = async ({ code }: Values) => {
    setFormError(null);
    try {
      const { recovery_codes, user } = await authApi.confirmMfaSetup(code);
      setResult({ codes: recovery_codes, user });
    } catch (err) {
      const problem = toProblem(err);
      if (problem.code === 'mfa_setup_missing') setSetup(null);
      setFormError(problem.message);
    }
  };

  const copyCodes = async () => {
    if (!result) return;
    try {
      await navigator.clipboard.writeText(result.codes.join('\n'));
      setCopied(true);
    } catch {
      setCopied(false);
    }
  };

  const signOut = onSignOut && (
    <button type="button" className={`${ui.secondaryButton} ${ui.compact}`} onClick={onSignOut}>
      {t('auth.signOut', 'Sign out')}
    </button>
  );

  if (result) {
    return (
      <AuthLayout
        wide
        title={t('auth.mfaSetup.codesTitle', 'Save your recovery codes')}
        description={t(
          'auth.mfaSetup.codesDescription',
          'If you lose your phone, each code lets you sign in once. This is the only time PakComply shows them.',
        )}
      >
        <ul className={styles.codes} aria-label={t('auth.mfaSetup.codesLabel', 'Recovery codes')}>
          {result.codes.map((c) => (
            <li key={c}>{c}</li>
          ))}
        </ul>
        <div className={styles.actionsRow}>
          <button type="button" className={ui.secondaryButton} onClick={copyCodes}>
            {copied ? t('auth.mfaSetup.copied', 'Codes copied') : t('auth.mfaSetup.copy', 'Copy codes')}
          </button>
          <button type="button" className={ui.primaryButton} onClick={() => setMe(result.user)}>
            {t('auth.mfaSetup.continue', 'I have saved my codes')}
          </button>
        </div>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout
      wide
      title={t('auth.mfaSetup.title', 'Set up two-step sign-in')}
      description={
        required
          ? t(
              'auth.mfaSetup.requiredDescription',
              'Administrators and Data Protection Officers must use an authenticator app. You can use Google Authenticator, Microsoft Authenticator or any TOTP app.',
            )
          : t('auth.mfaSetup.description', 'Add an authenticator app so a stolen password is not enough to sign in.')
      }
      footer={signOut}
    >
      <FormError message={formError} />
      {!setup ? (
        <button type="button" className={`${ui.primaryButton} ${authStyles.submit}`} onClick={start} disabled={starting}>
          {t('auth.mfaSetup.start', 'Set up authenticator app')}
        </button>
      ) : (
        <>
          <ol className={styles.steps}>
            <li>{t('auth.mfaSetup.step1', 'Open your authenticator app and scan this QR code.')}</li>
            <li>{t('auth.mfaSetup.step2', 'Enter the 6-digit code the app shows for PakComply.')}</li>
          </ol>
          <div className={styles.qrRow}>
            <img className={styles.qr} src={setup.qr_svg} alt={t('auth.mfaSetup.qrAlt', 'QR code for your authenticator app')} />
            <div className={styles.secret}>
              <span>{t('auth.mfaSetup.manual', 'Cannot scan? Enter this key instead:')}</span>
              <span className={styles.secretValue}>{setup.secret}</span>
            </div>
          </div>
          <form className={authStyles.form} onSubmit={handleSubmit(onSubmit)} noValidate>
            <TextField
              id="mfa-setup-code"
              label={t('auth.fields.totp', 'Authentication code')}
              autoComplete="one-time-code"
              inputMode="numeric"
              registration={register('code')}
              error={errors.code?.message}
            />
            <button type="submit" className={`${ui.primaryButton} ${authStyles.submit}`} disabled={isSubmitting}>
              {t('auth.mfaSetup.confirm', 'Turn on two-step sign-in')}
            </button>
          </form>
        </>
      )}
    </AuthLayout>
  );
};
