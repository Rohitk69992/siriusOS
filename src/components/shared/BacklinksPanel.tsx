import { ArrowUpRight, Link2 } from 'lucide-react';
import { Link } from 'react-router-dom';
import { useWorkspaceSnapshot } from '@/hooks/useWorkspaceData';
import type { EntityType } from '@/types/domain';
import { useQuery } from '@tanstack/react-query';
import { request } from '@/services/workspaceApi';
import { serverMode } from '@/services/workspace';
import { routes } from '@/utils/entityRoutes';
import { getBacklinksForRecord, type BacklinkEntry } from '@/utils/graph';

const TYPE_LABEL: Record<EntityType, string> = {
  resource: 'Resource',
  note: 'Note',
  task: 'Task',
  project: 'Project',
  collection: 'Collection',
  attachment: 'File',
  learning_track: 'Track',
  learning_topic: 'Topic',
  goal: 'Goal',
  database: 'Database',
  calendar_event: 'Event',
  inbox: 'Inbox',
};

export function BacklinksPanel({
  entityType,
  entityId,
}: {
  entityType: EntityType;
  entityId: string;
}) {
  const { data: snapshot } = useWorkspaceSnapshot();
  const incoming = useQuery({
    queryKey:['server','backlinks',entityType,entityId], enabled:serverMode, retry:false, gcTime:0,
    queryFn:({signal}) => request<{items:Omit<BacklinkEntry,'route'>[]}>(
      'graph/backlinks/' + entityType + '/' + encodeURIComponent(entityId), {signal}),
  });
  if (!snapshot) return null;
  if (serverMode && incoming.isError) return <button onClick={() => void incoming.refetch()}>Retry backlinks</button>;
  if (serverMode && !incoming.data) return <p>Loading backlinks…</p>;
  const backlinks = serverMode ? incoming.data!.items.map(item => ({
    ...item, route:routes[item.sourceType] + encodeURIComponent(item.sourceId),
  })) : getBacklinksForRecord(snapshot, entityType, entityId);

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between">
        <span className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-[var(--text-muted)]">
          <Link2 className="w-3.5 h-3.5" aria-hidden="true" />
          Backlinks ({backlinks.length})
        </span>
      </div>
      {backlinks.length === 0 ? (
        <p className="text-xs text-[var(--text-muted)]">
          No incoming references from notes, tasks, resources, or projects yet.
        </p>
      ) : (
        <ul className="divide-y divide-[var(--border-subtle)]">
          {backlinks.map((item) => (
            <li key={`${item.sourceType}:${item.sourceId}:${item.relationLabel}`}>
              <Link
                to={item.route}
                className="group flex items-center justify-between gap-2 rounded-[6px] px-2 py-2 -mx-2 hover:bg-[var(--bg-hover)] transition-colors"
              >
                <div className="min-w-0">
                  <p className="text-[12.5px] font-medium text-[var(--text-primary)] truncate">
                    {item.sourceTitle}
                  </p>
                  <p className="text-[11px] text-[var(--text-muted)]">
                    {TYPE_LABEL[item.sourceType]} · {item.relationLabel}
                  </p>
                </div>
                <ArrowUpRight className="w-3.5 h-3.5 text-[var(--text-muted)] group-hover:text-[var(--accent-primary)] shrink-0" />
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
