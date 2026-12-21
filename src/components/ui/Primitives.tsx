import * as TabsPrimitive from '@radix-ui/react-tabs';
import * as SwitchPrimitive from '@radix-ui/react-switch';
import * as CheckboxPrimitive from '@radix-ui/react-checkbox';
import * as TooltipPrimitive from '@radix-ui/react-tooltip';
import { Check } from 'lucide-react';
import { motion } from 'motion/react';
import type { ReactNode } from 'react';
import { MOTION_SPRINGS } from '@/styles/motion';

export function Tabs({
  value,
  onValueChange,
  children,
  className = '',
}: {
  value: string;
  onValueChange: (val: string) => void;
  children: ReactNode;
  className?: string;
}) {
  return (
    <TabsPrimitive.Root value={value} onValueChange={onValueChange} className={className}>
      {children}
    </TabsPrimitive.Root>
  );
}

export function TabsList({
  children,
  className = '',
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <TabsPrimitive.List
      className={`inline-flex items-center gap-1 rounded-[var(--radius-sm)] border border-[var(--border-primary)] bg-[var(--bg-subtle)] p-1 overflow-x-auto max-w-full ${className}`}
    >
      {children}
    </TabsPrimitive.List>
  );
}

export function TabsTrigger({
  value,
  children,
}: {
  value: string;
  children: ReactNode;
}) {
  return (
    <TabsPrimitive.Trigger
      value={value}
      className="px-3 py-1 text-[12.5px] font-medium rounded-[var(--radius-xs)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] data-[state=active]:bg-[var(--bg-elevated)] data-[state=active]:text-[var(--text-primary)] data-[state=active]:shadow-[var(--shadow-sm)] transition-all duration-150 whitespace-nowrap cursor-pointer"
    >
      {children}
    </TabsPrimitive.Trigger>
  );
}

export function TabsContent({
  value,
  children,
  className = '',
}: {
  value: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <TabsPrimitive.Content value={value} className={`focus:outline-none ${className}`}>
      {children}
    </TabsPrimitive.Content>
  );
}

export function Switch({
  checked,
  onCheckedChange,
  label,
  id,
  disabled,
}: {
  checked: boolean;
  onCheckedChange: (checked: boolean) => void;
  label?: string;
  id?: string;
  disabled?: boolean;
}) {
  return (
    <div className="inline-flex items-center gap-2.5">
      <SwitchPrimitive.Root
        id={id}
        checked={checked}
        onCheckedChange={onCheckedChange}
        disabled={disabled}
        aria-label={label}
        className="relative h-5 w-9 rounded-full border border-[var(--border-primary)] bg-[var(--bg-subtle)] data-[state=checked]:bg-[var(--accent-primary)] data-[state=checked]:border-[var(--accent-border)] transition-colors cursor-pointer disabled:opacity-50"
      >
        <SwitchPrimitive.Thumb asChild>
          <motion.span
            layout
            transition={MOTION_SPRINGS.crisp}
            className="block h-3.5 w-3.5 rounded-full bg-white shadow-sm translate-x-0.5 data-[state=checked]:translate-x-[18px]"
          />
        </SwitchPrimitive.Thumb>
      </SwitchPrimitive.Root>
      {label && (
        <label htmlFor={id} className="text-[13px] text-[var(--text-primary)] cursor-pointer">
          {label}
        </label>
      )}
    </div>
  );
}

export function Checkbox({
  checked,
  onCheckedChange,
  label,
  id,
  ariaLabel,
}: {
  checked: boolean;
  onCheckedChange: (checked: boolean) => void;
  label?: string;
  id?: string;
  ariaLabel?: string;
}) {
  return (
    <div className="inline-flex items-center gap-2">
      <CheckboxPrimitive.Root
        id={id}
        checked={checked}
        onCheckedChange={(v) => onCheckedChange(Boolean(v))}
        aria-label={ariaLabel ?? label}
        className="flex h-4 w-4 shrink-0 items-center justify-center rounded-[5px] border border-[var(--border-primary)] bg-[var(--bg-surface)] data-[state=checked]:bg-[var(--accent-primary)] data-[state=checked]:border-[var(--accent-border)] transition-colors cursor-pointer"
      >
        <CheckboxPrimitive.Indicator>
          <Check className="h-3 w-3 text-white stroke-[2.5]" />
        </CheckboxPrimitive.Indicator>
      </CheckboxPrimitive.Root>
      {label && (
        <label htmlFor={id} className="text-sm text-[var(--text-primary)] cursor-pointer">
          {label}
        </label>
      )}
    </div>
  );
}

export function Tooltip({
  content,
  children,
}: {
  content: string;
  children: ReactNode;
}) {
  return (
    <TooltipPrimitive.Provider delayDuration={250}>
      <TooltipPrimitive.Root>
        <TooltipPrimitive.Trigger asChild>{children}</TooltipPrimitive.Trigger>
        <TooltipPrimitive.Portal>
          <TooltipPrimitive.Content
            sideOffset={6}
            className="sirius-popover-animate celestial-surface-floating z-[60] rounded-[var(--radius-xs)] px-2.5 py-1 text-xs text-[var(--text-primary)]"
          >
            {content}
          </TooltipPrimitive.Content>
        </TooltipPrimitive.Portal>
      </TooltipPrimitive.Root>
    </TooltipPrimitive.Provider>
  );
}
