import { Activity } from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import { SpatialSurface } from '@/components/ui/SpatialSurface';
import {
  ItemRow,
  MinimalEmptyState,
  PageHeader,
} from '@/components/ui/WorkspacePrimitives';
import { useWorkspacePreferences, useWorkspaceSnapshot } from '@/hooks/useWorkspaceData';
import { formatTimestamp } from '@/utils/dates';

export function RecentActivityPage() {
  const { data: snapshot } = useWorkspaceSnapshot();
  const { data: prefs } = useWorkspacePreferences();
  if (!snapshot) return null;

  const tz = prefs?.timezone ?? 'Asia/Kolkata';
  const df = prefs?.dateFormat ?? 'DD MMM YYYY';

  return (
    <div className="space-y-6">
      <PageHeader
        title={
          <>
            <Activity className="w-5 h-5 text-[var(--accent-primary)]" />
            Recent Activity
          </>
        }
        subtitle="Chronological history of your captures, edits, completions, and restores."
      />

      {snapshot.activities.length === 0 ? (
        <SpatialSurface level="workspace" className="p-6">
          <MinimalEmptyState
            title="No recent activity yet"
            description="Your recent activity will appear here as you use SiriusOS."
          />
        </SpatialSurface>
      ) : (
        <SpatialSurface level="workspace" className="px-4 divide-y divide-[var(--border-subtle)]">
          {snapshot.activities.map((entry) => (
            <ItemRow
              key={entry.id}
              interactive={false}
              actions={
                <span className="font-mono text-[11.5px] tabular-nums text-[var(--text-muted)]">
                  {formatTimestamp(entry.timestamp, tz, df)}
                </span>
              }
            >
              <div className="flex items-center gap-2 flex-wrap text-[13.5px]">
                <Badge variant="neutral">{entry.entityType.replace('_', ' ')}</Badge>
                <span className="font-medium text-[var(--text-primary)]">{entry.action}</span>
                <span className="text-[var(--accent-starlight)] truncate">{entry.entityTitle}</span>
                {entry.details && (
                  <span className="text-[12px] text-[var(--text-muted)]">— {entry.details}</span>
                )}
              </div>
            </ItemRow>
          ))}
        </SpatialSurface>
      )}
    </div>
  );
}
