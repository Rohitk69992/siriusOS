import type { HTMLAttributes, ReactNode } from 'react';

export interface CardProps extends HTMLAttributes<HTMLDivElement> {
  children: ReactNode;
  elevated?: boolean;
  padding?: 'none' | 'sm' | 'md';
}

export function Card({
  children,
  elevated = false,
  padding = 'md',
  className = '',
  ...props
}: CardProps) {
  const padClass = padding === 'none' ? '' : padding === 'sm' ? 'p-3' : 'p-4';
  return (
    <div
      className={`rounded-[8px] border border-[var(--border-primary)] ${
        elevated ? 'bg-[var(--bg-elevated)]' : 'bg-[var(--bg-surface)]'
      } ${padClass} ${className}`}
      {...props}
    >
      {children}
    </div>
  );
}
