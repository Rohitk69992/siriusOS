import type { ReactNode } from 'react';
import * as DropdownMenuPrimitive from '@radix-ui/react-dropdown-menu';
import { ChevronDown, ChevronRight, MoreHorizontal } from 'lucide-react';
import { Link } from 'react-router-dom';
import { Button } from './Button';

export function PageHeader({
  title,
  subtitle,
  eyebrow,
  actions,
}: {
  title: ReactNode;
  subtitle?: string;
  eyebrow?: string;
  actions?: ReactNode;
}) {
  return (
    <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-[var(--border-subtle)]">
      <div className="min-w-0">
        {eyebrow && (
          <div className="text-[11px] font-medium uppercase tracking-[0.08em] text-[var(--accent-starlight)] mb-1">
            {eyebrow}
          </div>
        )}
        <h1 className="text-[22px] sm:text-[24px] font-semibold tracking-[-0.025em] text-[var(--text-primary)] leading-tight">
          {title}
        </h1>
        {subtitle && (
          <p className="text-[13px] text-[var(--text-secondary)] mt-1 max-w-2xl leading-relaxed">
            {subtitle}
          </p>
        )}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2 shrink-0">{actions}</div>}
    </div>
  );
}

export function ContentSection({
  title,
  count,
  action,
  children,
  className = '',
}: {
  title: string;
  count?: number;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={`space-y-3 ${className}`}>
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-baseline gap-2">
          <h2 className="text-[13.5px] font-semibold tracking-tight text-[var(--text-primary)]">
            {title}
          </h2>
          {count !== undefined && (
            <span className="font-mono text-[11px] tabular-nums text-[var(--text-muted)]">
              {count}
            </span>
          )}
        </div>
        {action && <div className="flex items-center gap-1.5">{action}</div>}
      </div>
      <div>{children}</div>
    </section>
  );
}

export function SectionDivider({ className = '' }: { className?: string }) {
  return <hr className={`border-0 border-t border-[var(--border-subtle)] my-1 ${className}`} />;
}

export function InlineMetric({
  label,
  value,
  to,
}: {
  label: string;
  value: string | number;
  to?: string;
}) {
  const inner = (
    <div className="inline-flex items-baseline gap-2 rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 py-1.5 transition-colors hover:border-[var(--border-active)]">
      <span className="font-mono text-sm font-semibold tabular-nums text-[var(--text-primary)]">
        {value}
      </span>
      <span className="text-xs text-[var(--text-secondary)]">{label}</span>
    </div>
  );

  if (to) {
    return (
      <Link to={to} className="inline-flex rounded-[var(--radius-sm)] focus:outline-none">
        {inner}
      </Link>
    );
  }
  return inner;
}

export function ItemRow({
  children,
  actions,
  className = '',
  interactive = true,
}: {
  children: ReactNode;
  actions?: ReactNode;
  className?: string;
  interactive?: boolean;
}) {
  return (
    <div
      className={`group flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-[var(--border-subtle)] py-[var(--density-pad-y)] px-2.5 -mx-2 rounded-[var(--radius-xs)] transition-colors duration-150 ${
        interactive ? 'hover:bg-[var(--bg-hover)]' : ''
      } ${className}`}
    >
      <div className="min-w-0 flex-1">{children}</div>
      {actions && (
        <div className="flex items-center gap-1 shrink-0 opacity-100 sm:opacity-75 sm:group-hover:opacity-100 transition-opacity duration-150">
          {actions}
        </div>
      )}
    </div>
  );
}

export function MinimalEmptyState({
  title,
  description,
  action,
  className = '',
}: {
  title: string;
  description?: string;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <div
      className={`rounded-[var(--radius-md)] border border-dashed border-[var(--border-primary)] bg-[var(--bg-subtle)]/50 px-5 py-7 text-center space-y-2 ${className}`}
    >
      <p className="text-sm font-medium text-[var(--text-primary)]">{title}</p>
      {description && (
        <p className="text-xs text-[var(--text-secondary)] max-w-md mx-auto leading-relaxed">
          {description}
        </p>
      )}
      {action && <div className="pt-2 flex justify-center">{action}</div>}
    </div>
  );
}

export interface OverflowMenuItem {
  label: string;
  onSelect: () => void;
  danger?: boolean;
  icon?: ReactNode;
}

export function ContextualActions({
  primary,
  overflow = [],
  menuLabel = 'More actions',
}: {
  primary?: ReactNode;
  overflow?: OverflowMenuItem[];
  menuLabel?: string;
}) {
  return (
    <div className="inline-flex items-center gap-1">
      {primary}
      {overflow.length > 0 && (
        <DropdownMenuPrimitive.Root>
          <DropdownMenuPrimitive.Trigger asChild>
            <Button
              size="xs"
              variant="ghost"
              aria-label={menuLabel}
              className="px-1.5 text-[var(--text-muted)] hover:text-[var(--text-primary)]"
            >
              <MoreHorizontal className="w-3.5 h-3.5" />
            </Button>
          </DropdownMenuPrimitive.Trigger>
          <DropdownMenuPrimitive.Portal>
            <DropdownMenuPrimitive.Content
              align="end"
              sideOffset={5}
              className="sirius-popover-animate celestial-surface-floating z-[60] min-w-[172px] rounded-[var(--radius-sm)] p-1.5"
            >
              {overflow.map((item) => (
                <DropdownMenuPrimitive.Item
                  key={item.label}
                  onSelect={item.onSelect}
                  className={`flex items-center gap-2 rounded-[var(--radius-xs)] px-2.5 py-1.5 text-xs outline-none cursor-pointer transition-colors ${
                    item.danger
                      ? 'text-[var(--status-error)] focus:bg-[var(--status-error-soft)]'
                      : 'text-[var(--text-primary)] focus:bg-[var(--bg-hover)]'
                  }`}
                >
                  {item.icon}
                  <span>{item.label}</span>
                </DropdownMenuPrimitive.Item>
              ))}
            </DropdownMenuPrimitive.Content>
          </DropdownMenuPrimitive.Portal>
        </DropdownMenuPrimitive.Root>
      )}
    </div>
  );
}

export function CompactNavigationGroup({
  label,
  collapsed = false,
  compact = false,
  onToggle,
  children,
}: {
  label: string;
  collapsed?: boolean;
  compact?: boolean;
  onToggle?: () => void;
  children: ReactNode;
}) {
  if (compact) {
    return (
      <div className="space-y-0.5 py-1 border-t first:border-t-0 border-[var(--border-subtle)]/60">
        {children}
      </div>
    );
  }
  return (
    <div className="space-y-1">
      {onToggle ? (
        <button
          type="button"
          onClick={onToggle}
          aria-expanded={!collapsed}
          className="flex w-full items-center justify-between px-2.5 py-1 text-[10.5px] font-semibold uppercase tracking-[0.08em] text-[var(--text-muted)] hover:text-[var(--text-secondary)] transition-colors cursor-pointer"
        >
          <span>{label}</span>
          {collapsed ? (
            <ChevronRight className="w-3 h-3 opacity-70" />
          ) : (
            <ChevronDown className="w-3 h-3 opacity-70" />
          )}
        </button>
      ) : (
        <div className="px-2.5 text-[10.5px] font-semibold uppercase tracking-[0.08em] text-[var(--text-muted)]">
          {label}
        </div>
      )}
      {!collapsed && <div className="space-y-0.5">{children}</div>}
    </div>
  );
}
