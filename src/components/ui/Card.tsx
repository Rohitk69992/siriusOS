import type { HTMLAttributes, MouseEvent, ReactNode } from 'react';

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
  spotlight = true,
  className = '',
  onMouseMove,
  ...props
}: CardProps) {
  const padClass = padding === 'none' ? '' : padding === 'sm' ? 'p-3' : 'p-4';

  const handleMouseMove = (e: MouseEvent<HTMLDivElement>) => {
    if (spotlight) {
      const rect = e.currentTarget.getBoundingClientRect();
      e.currentTarget.style.setProperty('--spotlight-x', `${e.clientX - rect.left}px`);
      e.currentTarget.style.setProperty('--spotlight-y', `${e.clientY - rect.top}px`);
    }
    onMouseMove?.(e);
  };

  return (
    <div
      onMouseMove={handleMouseMove}
      className={`rounded-[8px] border border-[var(--border-primary)] transition-[border-color,background-color] duration-[var(--motion-duration-micro)] ${
        spotlight ? 'sirius-spotlight' : ''
      } ${elevated ? 'bg-[var(--bg-elevated)]' : 'bg-[var(--bg-surface)]'} ${padClass} ${className}`}
      {...props}
    >
      {children}
    </div>
  );
}
