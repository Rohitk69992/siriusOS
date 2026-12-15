import { AlertOctagon, RefreshCw } from 'lucide-react';
import { Button } from '@/components/ui/Button';

export function ErrorState({
  title = 'Something went wrong',
  message = 'An unexpected error occurred while reading workspace data.',
  onRetry,
}: {
  title?: string;
  message?: string;
  onRetry?: () => void;
}) {
  return (
    <div
      role="alert"
      className="flex flex-col items-center justify-center text-center py-12 px-5 rounded-[var(--radius-lg)] border border-[rgba(248,113,113,0.32)] bg-[var(--status-error-soft)]/50 max-w-lg mx-auto"
    >
      <div className="mb-3 rounded-[var(--radius-md)] border border-[rgba(248,113,113,0.34)] bg-[var(--bg-elevated)] p-2.5 text-[var(--status-error)] shadow-[var(--shadow-sm)]">
        <AlertOctagon className="w-5 h-5" />
      </div>
      <h3 className="text-sm font-semibold text-[var(--text-primary)]">{title}</h3>
      <p className="text-xs text-[var(--text-secondary)] max-w-md mt-1 leading-relaxed">
        {message}
      </p>
      {onRetry && (
        <Button
          variant="secondary"
          size="sm"
          icon={<RefreshCw className="w-3.5 h-3.5" />}
          onClick={onRetry}
          className="mt-4"
        >
          Retry
        </Button>
      )}
    </div>
  );
}
