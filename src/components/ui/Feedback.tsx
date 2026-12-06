import type { ReactNode } from 'react';
import { AlertCircle, CheckCircle2, Info, AlertTriangle, X } from 'lucide-react';
import { AnimatePresence, motion } from 'motion/react';
import { MOTION_SPRINGS } from '@/styles/motion';
import { useUIStore } from '@/stores/useUIStore';

const ICON_MAP = {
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
      className="fixed bottom-4 right-4 z-[60] flex flex-col gap-2 w-[min(360px,calc(100vw-32px))] pointer-events-none"
    >
      <AnimatePresence initial={false}>
        {toasts.map((toast) => (
          <motion.div
            key={toast.id}
            layout
            initial={{ opacity: 0, y: 12, scale: 0.97 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 6, scale: 0.97 }}
            transition={MOTION_SPRINGS.crisp}
            className="pointer-events-auto flex items-start gap-2.5 rounded-[8px] border border-[var(--border-primary)] bg-[var(--bg-elevated)] px-3 py-2.5 shadow-[var(--shadow-md)]"
          >
            <div className="mt-0.5">{ICON_MAP[toast.variant]}</div>
            <div className="flex-1 min-w-0">
              <p className="text-[13px] font-medium text-[var(--text-primary)]">{toast.title}</p>
              {toast.description && (
                <p className="text-xs text-[var(--text-secondary)] mt-0.5 break-words">
                  {toast.description}
                </p>
              )}
              {toast.actionLabel && toast.onAction && (
                <button
                  type="button"
                  onClick={() => {
                    toast.onAction?.();
                    dismissToast(toast.id);
                  }}
                  className="mt-1.5 text-xs font-medium text-[var(--accent-primary)] hover:underline cursor-pointer"
                >
                  {toast.actionLabel}
                </button>
              )}
            </div>
            <button
              type="button"
              aria-label="Dismiss notification"
              onClick={() => dismissToast(toast.id)}
              className="text-[var(--text-muted)] hover:text-[var(--text-primary)] p-0.5 cursor-pointer"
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
      className={`animate-pulse rounded-[6px] bg-[var(--bg-elevated)] ${className}`}
      aria-hidden="true"
    />
  );
}

export function EmptyState({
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
    <div className="py-5 space-y-1.5">
      <h3 className="text-[14px] font-medium text-[var(--text-primary)]">{title}</h3>
      <p className="max-w-lg text-[12.5px] text-[var(--text-muted)]">{description}</p>
      {action && <div className="pt-2">{action}</div>}
    </div>
  );
}
