import type { ReactNode } from 'react';

export interface BadgeProps {
  children: ReactNode;
  variant?: 'neutral' | 'accent' | 'success' | 'warning' | 'error' | 'info';
  icon?: ReactNode;
  className?: string;
}

const BADGE_CLASSES: Record<NonNullable<BadgeProps['variant']>, string> = {
  neutral: 'bg-[var(--bg-elevated)] text-[var(--text-secondary)] border-[var(--border-primary)]',
  accent: 'bg-[var(--accent-soft)] text-[var(--accent-primary)] border-[var(--accent-border)]',
  success:
    'bg-[var(--status-success-soft)] text-[var(--status-success)] border-[color-mix(in_srgb,var(--status-success)_35%,transparent)]',
  warning:
    'bg-[var(--status-warning-soft)] text-[var(--status-warning)] border-[color-mix(in_srgb,var(--status-warning)_35%,transparent)]',
  error:
    'bg-[var(--status-error-soft)] text-[var(--status-error)] border-[color-mix(in_srgb,var(--status-error)_35%,transparent)]',
  info:
    'bg-[var(--status-info-soft)] text-[var(--status-info)] border-[color-mix(in_srgb,var(--status-info)_35%,transparent)]',
};

export function Badge({ children, variant = 'neutral', icon, className = '' }: BadgeProps) {
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-[5px] border px-1.5 py-0.5 text-[11px] font-medium leading-tight whitespace-nowrap ${BADGE_CLASSES[variant]} ${className}`}
    >
      {icon}
      {children}
    </span>
  );
}
