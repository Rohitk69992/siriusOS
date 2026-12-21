import type { HTMLAttributes, MouseEvent, ReactNode } from 'react';
import { cn } from '@/utils/cn';

export interface CardProps extends HTMLAttributes<HTMLDivElement> {
  children: ReactNode;
  elevated?: boolean;
  padding?: 'none' | 'sm' | 'md';
  spotlight?: boolean;
}

export function Card({
  children,
  elevated = false,
  padding = 'md',
  spotlight = false,
  className = '',
  onMouseMove,
  ...props
}: CardProps) {
  const padClass = padding === 'none' ? '' : padding === 'sm' ? 'p-3.5' : 'p-5';

  const handleMouseMove = (e: MouseEvent<HTMLDivElement>) => {
    if (spotlight) {
      const rect = e.currentTarget.getBoundingClientRect();
      e.currentTarget.style.setProperty('--spot-x', `${e.clientX - rect.left}px`);
      e.currentTarget.style.setProperty('--spot-y', `${e.clientY - rect.top}px`);
    }
    onMouseMove?.(e);
  };

  return (
    <div
      onMouseMove={handleMouseMove}
      className={cn(
        'rounded-[var(--radius-md)] border border-[var(--border-subtle)] shadow-[var(--shadow-sm)] transition-[border-color,background-color] duration-[var(--motion-duration-micro)]',
        spotlight && 'sirius-spotlight',
        elevated ? 'celestial-surface-panel' : 'celestial-surface-workspace',
        padClass,
        className,
      )}
      {...props}
    >
      {children}
    </div>
  );
}
