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

export function TabsList({ children, className = '' }: { children: ReactNode; className?: string }) {
  return (
    <TabsPrimitive.List
      className={`inline-flex items-center gap-1 rounded-[7px] border border-[var(--border-primary)] bg-[var(--bg-subtle)] p-0.5 overflow-x-auto max-w-full ${className}`}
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
      className="px-2.5 py-1 text-[12.5px] font-medium rounded-[5px] text-[var(--text-secondary)] hover:text-[var(--text-primary)] data-[state=active]:bg-[var(--bg-elevated)] data-[state=active]:text-[var(--text-primary)] transition-colors duration-150 whitespace-nowrap cursor-pointer"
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
        className="relative inline-flex h-5 w-9 shrink-0 cursor-pointer items-center rounded-full border border-[var(--border-primary)] bg-[var(--bg-elevated)] transition-colors data-[state=checked]:bg-[var(--accent-primary)] data-[state=checked]:border-transparent disabled:opacity-50"
      >
        <SwitchPrimitive.Thumb className="block h-3.5 w-3.5 translate-x-0.5 rounded-full bg-[var(--text-primary)] data-[state=checked]:bg-[var(--text-on-accent)] transition-transform data-[state=checked]:translate-x-4.5" />
      </SwitchPrimitive.Root>
      {label && (
        <label htmlFor={id} className="text-[13px] text-[var(--text-primary)] cursor-pointer select-none">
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
        aria-label={ariaLabel ?? label}
        checked={checked}
        onCheckedChange={(val) => onCheckedChange(val === true)}
        className="flex h-4 w-4 shrink-0 items-center justify-center rounded-[4px] border border-[var(--border-strong)] bg-[var(--bg-app)] data-[state=checked]:bg-[var(--accent-primary)] data-[state=checked]:border-[var(--accent-primary)] text-[var(--text-on-accent)] cursor-pointer transition-[background-color,border-color,transform] duration-[var(--motion-duration-micro)] active:scale-90"
      >
        <CheckboxPrimitive.Indicator asChild>
          <motion.span
            initial={{ scale: 0.6, opacity: 0 }}
            animate={{ scale: 1, opacity: 1 }}
            transition={MOTION_SPRINGS.checkmark}
            className="flex items-center justify-center"
          >
            <Check className="w-3 h-3 stroke-[2.5]" />
          </motion.span>
        </CheckboxPrimitive.Indicator>
      </CheckboxPrimitive.Root>
      {label && (
        <label htmlFor={id} className="text-[13px] text-[var(--text-primary)] cursor-pointer select-none">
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
    <TooltipPrimitive.Provider delayDuration={300}>
      <TooltipPrimitive.Root>
        <TooltipPrimitive.Trigger asChild>{children}</TooltipPrimitive.Trigger>
        <TooltipPrimitive.Portal>
          <TooltipPrimitive.Content
            sideOffset={5}
            className="sirius-popover-animate z-50 rounded-[6px] border border-[var(--border-primary)] bg-[var(--bg-elevated)] px-2.5 py-1 text-xs text-[var(--text-primary)] shadow-[var(--shadow-sm)]"
          >
            {content}
          </TooltipPrimitive.Content>
        </TooltipPrimitive.Portal>
      </TooltipPrimitive.Root>
    </TooltipPrimitive.Provider>
  );
}
