import { Activity } from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import { Card } from '@/components/ui/Card';
import { EmptyState } from '@/components/ui/Feedback';
import { useWorkspacePreferences, useWorkspaceSnapshot } from '@/hooks/useWorkspaceData';
import { formatTimestamp } from '@/utils/dates';

export function RecentActivityPage() {
  const { data: snapshot } = useWorkspaceSnapshot();
  const { data: prefs } = useWorkspacePreferences();
  if (!snapshot) return null;

  const tz = prefs?.timezone ?? 'Asia/Kolkata';
  const df = prefs?.dateFormat ?? 'DD MMM YYYY';

  return (
    <div className="space-y-5">
      <div className="border-b border-[var(--border-subtle)] pb-3">
        <h1 className="text-[24px] font-semibold text-[var(--text-primary)] flex items-center gap-2">
          <Activity className="w-5 h-5 text-[var(--accent-primary)]" />
          Recent Activity
        </h1>
        <p className="text-xs text-[var(--text-secondary)]">
          Chronological local audit log of workspace captures, edits, completions, and restores.
        </p>
      </div>

      {snapshot.activities.length === 0 ? (
        <EmptyState
          icon={<Activity className="w-5 h-5" />}
          title="No recent activity yet"
          description="Your recent activity will appear here as you use SiriusOS."
        />
      ) : (
        <Card padding="none">
          <ul className="divide-y divide-[var(--border-subtle)]">
            {snapshot.activities.map((entry) => (
              <li
                key={entry.id}
                className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 px-4 py-3 text-xs"
              >
                <div className="space-y-0.5 min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <Badge variant="neutral">{entry.entityType.replace('_', ' ')}</Badge>
                    <span className="font-medium text-[var(--text-primary)]">{entry.action}</span>
                    <span className="text-[var(--accent-primary)] truncate">{entry.entityTitle}</span>
                  </div>
                  {entry.details && (
                    <p className="text-[11.5px] text-[var(--text-muted)]">{entry.details}</p>
                  )}
                </div>
                <span className="font-mono text-[11px] text-[var(--text-muted)] shrink-0">
                  {formatTimestamp(entry.timestamp, tz, df)}
                </span>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}
