import type { InputHTMLAttributes, SelectHTMLAttributes, TextareaHTMLAttributes } from 'react';
import { useId } from 'react';

interface FieldWrapperProps {
  label?: string;
  hint?: string;
  error?: string;
  id?: string;
  className?: string;
}

export interface InputProps extends InputHTMLAttributes<HTMLInputElement>, FieldWrapperProps {
  mono?: boolean;
}

export function Input({
  label,
  hint,
  error,
  id,
  mono = false,
  className = '',
  ...props
}: InputProps) {
  const autoId = useId();
  const inputId = id ?? autoId;

  return (
    <div className="flex flex-col gap-1">
      {label && (
        <label
          htmlFor={inputId}
          className="text-xs font-medium text-[var(--text-secondary)]"
        >
          {label}
        </label>
      )}
      <input
        id={inputId}
        aria-invalid={Boolean(error)}
        aria-describedby={error ? `${inputId}-err` : hint ? `${inputId}-hint` : undefined}
        className={`h-8.5 w-full rounded-[6px] border bg-[var(--bg-app)] px-2.5 text-[13.5px] text-[var(--text-primary)] placeholder:text-[var(--text-muted)] transition-colors duration-150 focus:border-[var(--accent-primary)] focus:outline-none disabled:opacity-50 ${
          error ? 'border-[var(--status-error)]' : 'border-[var(--border-primary)]'
        } ${mono ? 'font-mono text-[12.5px]' : ''} ${className}`}
        {...props}
      />
      {error && (
        <span id={`${inputId}-err`} role="alert" className="text-xs text-[var(--status-error)]">
          {error}
        </span>
      )}
      {!error && hint && (
        <span id={`${inputId}-hint`} className="text-xs text-[var(--text-muted)]">
          {hint}
        </span>
      )}
    </div>
  );
}

export interface TextareaProps
  extends TextareaHTMLAttributes<HTMLTextAreaElement>,
    FieldWrapperProps {
  mono?: boolean;
}

export function Textarea({
  label,
  hint,
  error,
  id,
  mono = false,
  className = '',
  ...props
}: TextareaProps) {
  const autoId = useId();
  const textareaId = id ?? autoId;

  return (
    <div className="flex flex-col gap-1">
      {label && (
        <label
          htmlFor={textareaId}
          className="text-xs font-medium text-[var(--text-secondary)]"
        >
          {label}
        </label>
      )}
      <textarea
        id={textareaId}
        aria-invalid={Boolean(error)}
        className={`w-full rounded-[6px] border bg-[var(--bg-app)] px-2.5 py-2 text-[13.5px] text-[var(--text-primary)] placeholder:text-[var(--text-muted)] transition-colors duration-150 focus:border-[var(--accent-primary)] focus:outline-none disabled:opacity-50 ${
          error ? 'border-[var(--status-error)]' : 'border-[var(--border-primary)]'
        } ${mono ? 'font-mono text-[12.5px]' : ''} ${className}`}
        {...props}
      />
      {error && (
        <span role="alert" className="text-xs text-[var(--status-error)]">
          {error}
        </span>
      )}
      {!error && hint && <span className="text-xs text-[var(--text-muted)]">{hint}</span>}
    </div>
  );
}

export interface NativeSelectProps
  extends SelectHTMLAttributes<HTMLSelectElement>,
    FieldWrapperProps {}

export function NativeSelect({
  label,
  hint,
  error,
  id,
  className = '',
  children,
  ...props
}: NativeSelectProps) {
  const autoId = useId();
  const selectId = id ?? autoId;

  return (
    <div className="flex flex-col gap-1">
      {label && (
        <label
          htmlFor={selectId}
          className="text-xs font-medium text-[var(--text-secondary)]"
        >
          {label}
        </label>
      )}
      <select
        id={selectId}
        className={`h-8.5 rounded-[6px] border bg-[var(--bg-app)] px-2.5 text-[13px] text-[var(--text-primary)] transition-colors duration-150 focus:border-[var(--accent-primary)] focus:outline-none disabled:opacity-50 ${
          error ? 'border-[var(--status-error)]' : 'border-[var(--border-primary)]'
        } ${className}`}
        {...props}
      >
        {children}
      </select>
      {error && (
        <span role="alert" className="text-xs text-[var(--status-error)]">
          {error}
        </span>
      )}
      {!error && hint && <span className="text-xs text-[var(--text-muted)]">{hint}</span>}
    </div>
  );
}
