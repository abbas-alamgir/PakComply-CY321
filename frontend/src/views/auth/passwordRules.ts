import { TFunction } from 'i18next';
import { z } from 'zod';

/** Mirrors the server's minimum; the server still runs the full Django validators. */
export const PASSWORD_MIN_LENGTH = 12;

export const passwordSchema = (t: TFunction) =>
  z
    .string()
    .min(PASSWORD_MIN_LENGTH, t('auth.errors.passwordLength', 'Use at least 12 characters.'))
    .max(128, t('auth.errors.passwordMax', 'Use 128 characters or fewer.'));
