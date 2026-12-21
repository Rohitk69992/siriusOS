import { forwardRef, type HTMLAttributes, type MouseEvent, type ReactNode } from 'react';
import { cn } from '@/utils/cn';

export type SpatialMaterialLevel = 'base' | 'workspace' | 'panel' | 'floating' | 'modal';

export interface SpatialSurfaceProps extends HTMLAttributes<HTMLDivElement> {
  level?: SpatialMaterialLevel;
  spotlight?: boolean;
  interactive?: boolean;
  children?: ReactNode;
}

const LEVEL_CLASS_MAP: Record<SpatialMaterialLevel, string> = {
  base: 'bg-[var(--bg-app)] border border-transparent',
  workspace: 'celestial-surface-workspace',
  panel: 'celestial-surface-panel',
  floating: 'celestial-surface-floating',
  modal: 'celestial-surface-modal',
};

/**
 * Reusable Celestial surface implementing the 5-tier spatial elevation hierarchy
 * with restrained specular borders, opaque performance fallbacks, and optional
 * pointer-following ambient highlight in non-Focus modes.
 */
export const SpatialSurface = forwardRef<HTMLDivElement, SpatialSurfaceProps>(
  function SpatialSurface(
    {
      level = 'panel',
      spotlight = false,
      interactive = false,
      className = '',
      onMouseMove,
      children,
      ...rest
    },
    ref,
  ) {
    const handleMouseMove = (event: MouseEvent<HTMLDivElement>) => {
      if (spotlight) {
        const rect = event.currentTarget.getBoundingClientRect();
        event.currentTarget.style.setProperty('--spot-x', `${event.clientX - rect.left}px`);
        event.currentTarget.style.setProperty('--spot-y', `${event.clientY - rect.top}px`);
      }
      onMouseMove?.(event);
    };

    return (
      <div
        ref={ref}
        onMouseMove={handleMouseMove}
        className={cn(
          'rounded-[var(--radius-md)] transition-colors duration-150',
          LEVEL_CLASS_MAP[level],
          spotlight && 'sirius-spotlight',
          interactive && 'hover:border-[var(--border-active)]',
          className,
        )}
        {...rest}
      >
        {children}
      </div>
    );
  },
);

export function KbdPill({ children, className = '' }: { children: ReactNode; className?: string }) {
  return (
    <kbd
      className={cn(
        'inline-flex items-center justify-center rounded-[5px] border border-[var(--border-primary)] bg-[var(--bg-subtle)] px-1.5 py-0.5 font-mono text-[10px] font-medium leading-none text-[var(--text-secondary)] shadow-[inset_0_-1px_0_rgba(0,0,0,0.2)]',
        className,
      )}
    >
      {children}
    </kbd>
  );
}
