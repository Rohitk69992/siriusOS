import { InlineMetric } from '@/components/ui/WorkspacePrimitives';

export interface InlineMetricsProps {
  inboxCount: number;
  vaultCount: number;
  notesCount: number;
  pendingTasksCount: number;
  dueRevisionCount: number;
}

export function InlineMetrics({
  inboxCount,
  vaultCount,
  notesCount,
  pendingTasksCount,
  dueRevisionCount,
}: InlineMetricsProps) {
  return (
    <nav
      aria-label="Workspace statistics"
      className="flex flex-wrap items-center gap-x-4 gap-y-1.5 py-1 text-[12.5px]"
    >
      <InlineMetric label="Inbox" value={inboxCount} to="/inbox" />
      <span className="text-[var(--border-strong)]" aria-hidden="true">
        ·
      </span>
      <InlineMetric label="Resources" value={vaultCount} to="/knowledge/vault" />
      <span className="text-[var(--border-strong)]" aria-hidden="true">
        ·
      </span>
      <InlineMetric label="Notes" value={notesCount} to="/knowledge/notes" />
      <span className="text-[var(--border-strong)]" aria-hidden="true">
        ·
      </span>
      <InlineMetric label="Pending Tasks" value={pendingTasksCount} to="/execution/tasks" />
      <span className="text-[var(--border-strong)]" aria-hidden="true">
        ·
      </span>
      <InlineMetric label="Due Revisions" value={dueRevisionCount} to="/learning/revision" />
    </nav>
  );
}
