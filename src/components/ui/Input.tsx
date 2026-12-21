import {
  useId,
  type InputHTMLAttributes,
  type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
} from 'react';
import { cn } from '@/utils/cn';

interface FieldWrapperProps {
  label?: string;
  hint?: string;
  error?: string;
  mono?: boolean;
  wrapperClassName?: string;
}

function renderFieldFeedback(feedbackId: string, error?: string, hint?: string) {
  if (error) {
    return (
      <p id={feedbackId} role="alert" className="text-xs text-[var(--status-error)]">
        {error}
      </p>
    );
  }
  if (hint) {
    return (
      <p id={feedbackId} className="text-[11px] text-[var(--text-muted)]">
        {hint}
      </p>
    );
  }
  return null;
}

export interface InputProps extends InputHTMLAttributes<HTMLInputElement>, FieldWrapperProps {}

export function Input({
  label,
  hint,
  error,
  mono,
  wrapperClassName,
  id,
  className = '',
  ...props
}: InputProps) {
  const autoId = useId();
  const inputId = id ?? autoId;
  const feedbackId = `${inputId}-feedback`;

  return (
    <div className={cn('space-y-1.5', wrapperClassName ?? 'w-full')}>
      {label && (
        <label
          htmlFor={inputId}
          className="block text-xs font-medium text-[var(--text-secondary)]"
        >
          {label}
        </label>
      )}
      <input
        id={inputId}
        aria-invalid={error ? 'true' : undefined}
        aria-describedby={error || hint ? feedbackId : undefined}
        className={cn(
          'w-full h-9 rounded-[var(--radius-sm)] border bg-[var(--bg-surface)] px-3 text-[13px] text-[var(--text-primary)] placeholder:text-[var(--text-muted)] transition-colors focus:border-[var(--border-active)]',
          error ? 'border-[var(--status-error)]' : 'border-[var(--border-primary)]',
          mono && 'font-mono text-xs',
          className,
        )}
        {...props}
      />
      {renderFieldFeedback(feedbackId, error, hint)}
    </div>
  );
}

export interface TextareaProps
  extends TextareaHTMLAttributes<HTMLTextAreaElement>,
    FieldWrapperProps {}

export function Textarea({
  label,
  hint,
  error,
  mono,
  wrapperClassName,
  id,
  className = '',
  ...props
}: TextareaProps) {
  const autoId = useId();
  const textareaId = id ?? autoId;
  const feedbackId = `${textareaId}-feedback`;

  return (
    <div className={cn('space-y-1.5', wrapperClassName ?? 'w-full')}>
      {label && (
        <label
          htmlFor={textareaId}
          className="block text-xs font-medium text-[var(--text-secondary)]"
        >
          {label}
        </label>
      )}
      <textarea
        id={textareaId}
        aria-invalid={error ? 'true' : undefined}
        aria-describedby={error || hint ? feedbackId : undefined}
        className={cn(
          'w-full rounded-[var(--radius-sm)] border bg-[var(--bg-surface)] px-3 py-2 text-[13px] text-[var(--text-primary)] placeholder:text-[var(--text-muted)] transition-colors focus:border-[var(--border-active)]',
          error ? 'border-[var(--status-error)]' : 'border-[var(--border-primary)]',
          mono && 'font-mono text-xs',
          className,
        )}
        {...props}
      />
      {renderFieldFeedback(feedbackId, error, hint)}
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
  wrapperClassName,
  id,
  className = '',
  children,
  ...props
}: NativeSelectProps) {
  const autoId = useId();
  const selectId = id ?? autoId;
  const feedbackId = `${selectId}-feedback`;
  const resolvedWrapper =
    wrapperClassName ?? (className.includes('w-auto') ? 'w-full sm:w-auto' : 'w-full');

  return (
    <div className={cn('space-y-1.5', resolvedWrapper)}>
      {label && (
        <label
          htmlFor={selectId}
          className="block text-xs font-medium text-[var(--text-secondary)]"
        >
          {label}
        </label>
      )}
      <select
        id={selectId}
        aria-invalid={error ? 'true' : undefined}
        aria-describedby={error || hint ? feedbackId : undefined}
        className={cn(
          'w-full h-9 rounded-[var(--radius-sm)] border bg-[var(--bg-surface)] px-2.5 text-[13px] text-[var(--text-primary)] transition-colors focus:border-[var(--border-active)]',
          error ? 'border-[var(--status-error)]' : 'border-[var(--border-primary)]',
          className,
        )}
        {...props}
      >
        {children}
      </select>
      {renderFieldFeedback(feedbackId, error, hint)}
    </div>
  );
}
