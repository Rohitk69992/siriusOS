import { InlineMetric } from '@/components/ui/WorkspacePrimitives';

interface InlineMetricsProps {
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
      className="flex flex-wrap items-center gap-2 py-0.5 text-[12.5px]"
    >
      <InlineMetric label="Inbox" value={inboxCount} to="/inbox" />
      <InlineMetric label="Resources" value={vaultCount} to="/knowledge/vault" />
      <InlineMetric label="Notes" value={notesCount} to="/knowledge/notes" />
      <InlineMetric label="Pending Tasks" value={pendingTasksCount} to="/execution/tasks" />
      <InlineMetric label="Due Revisions" value={dueRevisionCount} to="/learning/revision" />
    </nav>
  );
}
