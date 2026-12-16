import React from 'react';
import { UseFormRegisterReturn } from 'react-hook-form';
import ui from '../styles/ui.module.css';

interface TextFieldProps {
  id: string;
  label: string;
  registration: UseFormRegisterReturn;
  error?: string;
  hint?: string;
  type?: string;
  autoComplete?: string;
  inputMode?: React.HTMLAttributes<HTMLInputElement>['inputMode'];
  autoFocus?: boolean;
}

/** Label, input, hint and error, wired together for screen readers. */
export const TextField: React.FC<TextFieldProps> = ({
  id,
  label,
  registration,
  error,
  hint,
  type = 'text',
  autoComplete,
  inputMode,
  autoFocus,
}) => {
  const hintId = hint ? `${id}-hint` : undefined;
  const errorId = error ? `${id}-error` : undefined;
  const describedBy = [hintId, errorId].filter(Boolean).join(' ') || undefined;
  return (
    <div className={ui.field}>
      <label htmlFor={id} className={ui.fieldLabel}>{label}</label>
      <input
        id={id}
        type={type}
        className={ui.input}
        autoComplete={autoComplete}
        inputMode={inputMode}
        autoFocus={autoFocus}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy}
        {...registration}
      />
      {hint && <span id={hintId} className={ui.fieldHint}>{hint}</span>}
      {error && <span id={errorId} className={ui.fieldError}>{error}</span>}
    </div>
  );
};

/** A form-level error the user can act on. */
export const FormError: React.FC<{ message?: string | null }> = ({ message }) =>
  message ? <div className={ui.errorNotice} role="alert">{message}</div> : null;
