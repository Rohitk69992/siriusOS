import type { ReactNode } from 'react';
import { AlertCircle, CheckCircle2, Info, AlertTriangle, X } from 'lucide-react';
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

  if (toasts.length === 0) return null;

  return (
    <div
      aria-live="polite"
      aria-label="Notifications"
      className="fixed bottom-4 right-4 z-[60] flex flex-col gap-2 w-[min(360px,calc(100vw-32px))] pointer-events-none"
    >
      {toasts.map((toast) => (
        <div
          key={toast.id}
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
        </div>
      ))}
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
    <div className="flex flex-col items-center justify-center text-center rounded-[8px] border border-dashed border-[var(--border-primary)] bg-[var(--bg-subtle)] px-6 py-10">
      {icon && (
        <div className="mb-3 flex h-10 w-10 items-center justify-center rounded-[8px] border border-[var(--border-primary)] bg-[var(--bg-surface)] text-[var(--text-muted)]">
          {icon}
        </div>
      )}
      <h3 className="text-[14.5px] font-semibold text-[var(--text-primary)]">{title}</h3>
      <p className="mt-1 max-w-md text-[13px] text-[var(--text-secondary)]">{description}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}
