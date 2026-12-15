import type { ReactNode } from 'react';
import { cn } from '@/utils/cn';

export interface BadgeProps {
  children: ReactNode;
  variant?: 'neutral' | 'accent' | 'success' | 'warning' | 'error' | 'info';
  icon?: ReactNode;
  className?: string;
}

const BADGE_CLASSES: Record<NonNullable<BadgeProps['variant']>, string> = {
  neutral:
    'bg-[var(--bg-elevated)] text-[var(--text-secondary)] border-[var(--border-primary)]',
  accent:
    'bg-[var(--accent-soft)] text-[var(--accent-starlight)] border-[var(--accent-border)]',
  success:
    'bg-[var(--status-success-soft)] text-[var(--status-success)] border-[rgba(52,211,153,0.3)]',
  warning:
    'bg-[var(--status-warning-soft)] text-[var(--status-warning)] border-[rgba(251,191,36,0.32)]',
  error:
    'bg-[var(--status-error-soft)] text-[var(--status-error)] border-[rgba(248,113,113,0.34)]',
  info:
    'bg-[var(--status-info-soft)] text-[var(--status-info)] border-[rgba(103,232,249,0.3)]',
};

export function Badge({ children, variant = 'neutral', icon, className = '' }: BadgeProps) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium leading-tight tracking-tight',
        BADGE_CLASSES[variant],
        className,
      )}
    >
      {icon}
      {children}
    </span>
  );
}
