import { AlertTriangle, RotateCcw } from 'lucide-react';
import { Button } from '@/components/ui/Button';

export function ErrorState({
  title = 'Something went wrong',
  message = 'An unexpected error occurred while reading local workspace data.',
  onRetry,
}: {
  title?: string;
  message?: string;
  onRetry?: () => void;
}) {
  return (
    <div
      role="alert"
      className="flex flex-col items-center justify-center rounded-[8px] border border-[color-mix(in_srgb,var(--status-error)_40%,transparent)] bg-[var(--status-error-soft)] px-6 py-8 text-center"
    >
      <AlertTriangle className="w-7 h-7 text-[var(--status-error)] mb-2" />
      <h2 className="text-[15px] font-semibold text-[var(--text-primary)]">{title}</h2>
      <p className="mt-1 max-w-md text-[13px] text-[var(--text-secondary)]">{message}</p>
      {onRetry && (
        <Button
          variant="secondary"
          size="sm"
          icon={<RotateCcw className="w-3.5 h-3.5" />}
          className="mt-4"
          onClick={onRetry}
        >
          Retry
        </Button>
      )}
    </div>
  );
}
