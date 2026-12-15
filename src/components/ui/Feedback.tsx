import { AlertCircle, CheckCircle2, Info, X, AlertTriangle } from 'lucide-react';
import { AnimatePresence, motion } from 'motion/react';
import type { ReactNode } from 'react';
import { MOTION_EASING } from '@/styles/motion';
import { useUIStore, type ToastMessage } from '@/stores/useUIStore';

const ICON_MAP: Record<ToastMessage['variant'], ReactNode> = {
  info: <Info className="w-4 h-4 text-[var(--status-info)] shrink-0" />,
  success: <CheckCircle2 className="w-4 h-4 text-[var(--status-success)] shrink-0" />,
  warning: <AlertTriangle className="w-4 h-4 text-[var(--status-warning)] shrink-0" />,
  error: <AlertCircle className="w-4 h-4 text-[var(--status-error)] shrink-0" />,
};

export function ToastViewport() {
  const toasts = useUIStore((s) => s.toasts);
  const dismissToast = useUIStore((s) => s.dismissToast);

  return (
    <div
      aria-live="polite"
      aria-label="Notifications"
      className="fixed bottom-4 right-4 z-[65] flex flex-col gap-2 w-[min(368px,calc(100vw-32px))] pointer-events-none"
    >
      <AnimatePresence initial={false}>
        {toasts.map((toast) => (
          <motion.div
            key={toast.id}
            layout
            initial={{ opacity: 0, y: 12, scale: 0.97 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 8, scale: 0.97 }}
            transition={{ duration: 0.2, ease: MOTION_EASING.out }}
            className="pointer-events-auto celestial-surface-floating flex items-start gap-2.5 rounded-[var(--radius-md)] p-3.5"
          >
            <div className="mt-0.5">{ICON_MAP[toast.variant]}</div>
            <div className="flex-1 min-w-0">
              <div className="text-sm font-medium text-[var(--text-primary)]">{toast.title}</div>
              {toast.description && (
                <div className="text-xs text-[var(--text-secondary)] mt-0.5 leading-relaxed">
                  {toast.description}
                </div>
              )}
              {toast.actionLabel && toast.onAction && (
                <button
                  type="button"
                  onClick={() => {
                    toast.onAction?.();
                    dismissToast(toast.id);
                  }}
                  className="mt-1.5 text-xs font-medium text-[var(--accent-starlight)] hover:underline cursor-pointer"
                >
                  {toast.actionLabel}
                </button>
              )}
            </div>
            <button
              type="button"
              aria-label="Dismiss notification"
              onClick={() => dismissToast(toast.id)}
              className="text-[var(--text-muted)] hover:text-[var(--text-primary)] p-1 rounded-[var(--radius-xs)] hover:bg-[var(--bg-hover)] cursor-pointer"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </motion.div>
        ))}
      </AnimatePresence>
    </div>
  );
}

export function Skeleton({ className = '' }: { className?: string }) {
  return (
    <div
      className={`animate-pulse rounded-[var(--radius-sm)] border border-[var(--border-subtle)]/70 bg-[var(--bg-elevated)] ${className}`}
      aria-hidden="true"
    />
  );
}

export function EmptyState({
  icon,
  title,
  description,
  action,
}: {
  icon?: ReactNode;
  title: string;
  description: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center text-center py-12 px-4 rounded-[var(--radius-lg)] border border-dashed border-[var(--border-primary)] bg-[var(--bg-surface)]/75">
      {icon && (
        <div className="mb-3 rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--bg-elevated)] p-3 text-[var(--accent-starlight)] shadow-[var(--shadow-sm)]">
          {icon}
        </div>
      )}
      <h3 className="text-[15px] font-semibold text-[var(--text-primary)]">{title}</h3>
      <p className="text-sm text-[var(--text-secondary)] max-w-md mt-1 leading-relaxed">
        {description}
      </p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}
