import type { ReactNode } from 'react';
import * as DropdownMenuPrimitive from '@radix-ui/react-dropdown-menu';
import { ChevronDown, MoreHorizontal } from 'lucide-react';
import { AnimatePresence, motion } from 'motion/react';
import { Link } from 'react-router-dom';
import { MOTION_DURATIONS, MOTION_EASING } from '@/styles/motion';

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
    <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-3 pb-4 border-b border-[var(--border-subtle)]">
      <div className="min-w-0">
        {eyebrow && (
          <div className="text-[11.5px] font-medium text-[var(--text-muted)] mb-1">
            {eyebrow}
          </div>
        )}
        <h1 className="text-[26px] sm:text-[28px] font-semibold tracking-[-0.025em] text-[var(--text-primary)] leading-tight flex items-center gap-2.5">
          {title}
        </h1>
        {subtitle && (
          <p className="mt-1 text-[13px] text-[var(--text-secondary)] max-w-2xl">
            {subtitle}
          </p>
        )}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-1.5 shrink-0">{actions}</div>}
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
    <section className={`space-y-2.5 ${className}`}>
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-baseline gap-2">
          <h2 className="text-[16px] sm:text-[17px] font-semibold tracking-[-0.015em] text-[var(--text-primary)]">
            {title}
          </h2>
          {count !== undefined && (
            <span className="text-[12px] font-mono text-[var(--text-muted)]">{count}</span>
          )}
        </div>
        {action && <div className="shrink-0">{action}</div>}
      </div>
      {children}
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
    <span className="inline-flex items-baseline gap-1.5 text-[12.5px] whitespace-nowrap">
      <span className="text-[var(--text-muted)]">{label}</span>
      <span className="font-mono font-medium text-[var(--text-primary)] tabular-nums">
        {value}
      </span>
    </span>
  );
  if (to) {
    return (
      <Link
        to={to}
        className="rounded-[5px] px-1.5 py-0.5 -mx-1.5 hover:bg-[var(--bg-hover)] transition-colors"
      >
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
      className={`group flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-[var(--border-subtle)] py-[var(--density-pad-y)] px-2 -mx-2 rounded-[6px] transition-colors duration-150 ${
        interactive ? 'hover:bg-[var(--bg-hover)]' : ''
      } ${className}`}
    >
      <div className="min-w-0 flex-1">{children}</div>
      {actions && (
        <div className="flex items-center gap-1 shrink-0 sm:opacity-75 sm:group-hover:opacity-100 sm:group-focus-within:opacity-100 transition-opacity">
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
    <div className={`py-3 space-y-1.5 ${className}`}>
      <p className="text-[13.5px] font-medium text-[var(--text-secondary)]">{title}</p>
      {description && (
        <p className="text-[12.5px] text-[var(--text-muted)] max-w-xl">{description}</p>
      )}
      {action && <div className="pt-1">{action}</div>}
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
  overflow,
  menuLabel = 'More actions',
}: {
  primary?: ReactNode;
  overflow?: OverflowMenuItem[];
  menuLabel?: string;
}) {
  return (
    <div className="inline-flex items-center gap-0.5">
      {primary}
      {overflow && overflow.length > 0 && (
        <DropdownMenuPrimitive.Root>
          <DropdownMenuPrimitive.Trigger asChild>
            <button
              type="button"
              aria-label={menuLabel}
              className="rounded-[5px] p-1 text-[var(--text-muted)] hover:bg-[var(--bg-active)] hover:text-[var(--text-primary)] cursor-pointer"
            >
              <MoreHorizontal className="w-3.5 h-3.5" />
            </button>
          </DropdownMenuPrimitive.Trigger>
          <DropdownMenuPrimitive.Portal>
            <DropdownMenuPrimitive.Content
              align="end"
              sideOffset={4}
              className="sirius-popover-animate z-50 min-w-[160px] rounded-[8px] border border-[var(--border-primary)] bg-[var(--bg-elevated)] p-1 shadow-[var(--shadow-md)]"
            >
              {overflow.map((item) => (
                <DropdownMenuPrimitive.Item
                  key={item.label}
                  onSelect={item.onSelect}
                  className={`flex items-center gap-2 rounded-[5px] px-2.5 py-1.5 text-xs outline-none cursor-pointer ${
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
  collapsed,
  compact,
  onToggle,
  children,
}: {
  label: string;
  collapsed: boolean;
  compact: boolean;
  onToggle: () => void;
  children: ReactNode;
}) {
  const showChildren = !collapsed || compact;
  return (
    <div className="space-y-0.5">
      {!compact && (
        <button
          type="button"
          onClick={onToggle}
          aria-expanded={!collapsed}
          className="flex w-full items-center justify-between px-2 py-1 text-[11px] font-medium text-[var(--text-muted)] hover:text-[var(--text-secondary)] cursor-pointer transition-colors"
        >
          <span>{label}</span>
          <ChevronDown
            className={`w-3 h-3 opacity-70 transition-transform duration-[var(--motion-duration-micro)] ${
              collapsed ? '-rotate-90' : 'rotate-0'
            }`}
          />
        </button>
      )}
      <AnimatePresence initial={false}>
        {showChildren && (
          <motion.div
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: 'auto' }}
            exit={{ opacity: 0, height: 0 }}
            transition={{ duration: MOTION_DURATIONS.base, ease: MOTION_EASING.out }}
            className="overflow-hidden"
          >
            {children}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
