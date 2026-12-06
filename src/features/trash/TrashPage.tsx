import { useState } from 'react';
import { RotateCcw, Trash2 } from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { ConfirmDialog } from '@/components/ui/Dialog';
import { EmptyState } from '@/components/ui/Feedback';
import {
  useWorkspaceMutation,
  useWorkspacePreferences,
  useWorkspaceSnapshot,
} from '@/hooks/useWorkspaceData';
import { workspaceService } from '@/services/mock/mockWorkspaceService';
import { useUIStore } from '@/stores/useUIStore';
import { formatTimestamp } from '@/utils/dates';

interface TrashedEntry {
  entityType: string;
  id: string;
  title: string;
  deletedAt: string;
}

export function TrashPage() {
  const { data: snapshot } = useWorkspaceSnapshot();
  const { data: prefs } = useWorkspacePreferences();
  const pushToast = useUIStore((s) => s.pushToast);

  const [confirmEmpty, setConfirmEmpty] = useState(false);
  const [confirmPerm, setConfirmPerm] = useState<TrashedEntry | null>(null);

  const restore = useWorkspaceMutation(
    ({ entityType, id }: { entityType: string; id: string }) =>
      workspaceService.restoreEntity(entityType, id),
  );
  const permDelete = useWorkspaceMutation(
    ({ entityType, id }: { entityType: string; id: string }) =>
      workspaceService.permanentlyDeleteEntity(entityType, id),
  );
  const emptyTrash = useWorkspaceMutation(() => workspaceService.emptyTrash(), {
    successToast: 'Trash emptied permanently',
  });

  if (!snapshot) return null;

  const tz = prefs?.timezone ?? 'Asia/Kolkata';
  const df = prefs?.dateFormat ?? 'DD MMM YYYY';

  const entries: TrashedEntry[] = [
    ...snapshot.resources
      .filter((x) => x.deletedAt)
      .map((x) => ({ entityType: 'resource', id: x.id, title: x.title, deletedAt: x.deletedAt! })),
    ...snapshot.notes
      .filter((x) => x.deletedAt)
      .map((x) => ({
        entityType: 'note',
        id: x.id,
        title: x.title || 'Untitled note',
        deletedAt: x.deletedAt!,
      })),
    ...snapshot.tasks
      .filter((x) => x.deletedAt)
      .map((x) => ({ entityType: 'task', id: x.id, title: x.title, deletedAt: x.deletedAt! })),
    ...snapshot.projects
      .filter((x) => x.deletedAt)
      .map((x) => ({ entityType: 'project', id: x.id, title: x.name, deletedAt: x.deletedAt! })),
    ...snapshot.collections
      .filter((x) => x.deletedAt)
      .map((x) => ({ entityType: 'collection', id: x.id, title: x.name, deletedAt: x.deletedAt! })),
    ...snapshot.attachments
      .filter((x) => x.deletedAt)
      .map((x) => ({ entityType: 'attachment', id: x.id, title: x.name, deletedAt: x.deletedAt! })),
    ...snapshot.inbox
      .filter((x) => x.deletedAt)
      .map((x) => ({ entityType: 'inbox', id: x.id, title: x.title, deletedAt: x.deletedAt! })),
    ...snapshot.goals
      .filter((x) => x.deletedAt)
      .map((x) => ({ entityType: 'goal', id: x.id, title: x.title, deletedAt: x.deletedAt! })),
    ...snapshot.databases
      .filter((x) => x.deletedAt)
      .map((x) => ({ entityType: 'database', id: x.id, title: x.name, deletedAt: x.deletedAt! })),
    ...snapshot.calendarEvents
      .filter((x) => x.deletedAt)
      .map((x) => ({ entityType: 'calendar_event', id: x.id, title: x.title, deletedAt: x.deletedAt! })),
  ].sort((a, b) => b.deletedAt.localeCompare(a.deletedAt));

  return (
    <div className="space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-[var(--border-subtle)] pb-3">
        <div>
          <h1 className="text-[24px] font-semibold text-[var(--text-primary)] flex items-center gap-2">
            <Trash2 className="w-5 h-5 text-[var(--status-error)]" />
            Trash
          </h1>
          <p className="text-xs text-[var(--text-secondary)]">
            Soft-deleted items remain recoverable until permanently deleted. Archived records stay in their module filters, separate from Trash.
          </p>
        </div>

        {entries.length > 0 && (
          <div className="flex items-center gap-2">
            <Button
              size="sm"
              variant="secondary"
              icon={<RotateCcw className="w-3.5 h-3.5" />}
              onClick={async () => {
                for (const item of entries) {
                  await restore.mutateAsync({ entityType: item.entityType, id: item.id });
                }
                pushToast({ title: `Restored ${entries.length} item(s)`, variant: 'success' });
              }}
            >
              Restore All ({entries.length})
            </Button>
            <Button
              size="sm"
              variant="danger"
              icon={<Trash2 className="w-3.5 h-3.5" />}
              onClick={() => setConfirmEmpty(true)}
            >
              Empty Trash
            </Button>
          </div>
        )}
      </div>

      {entries.length === 0 ? (
        <EmptyState
          icon={<Trash2 className="w-5 h-5" />}
          title="Trash is empty"
          description="Items deleted from Inbox, Vault, Notes, Tasks, Projects, Collections, or Library appear here for safe recovery."
        />
      ) : (
        <Card padding="none">
          <ul className="divide-y divide-[var(--border-subtle)]">
            {entries.map((entry) => (
              <li
                key={`${entry.entityType}:${entry.id}`}
                className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 px-4 py-3 text-xs"
              >
                <div className="min-w-0 space-y-0.5">
                  <div className="flex items-center gap-2">
                    <Badge variant="neutral">{entry.entityType.replace('_', ' ')}</Badge>
                    <span className="font-medium text-[var(--text-primary)] truncate">
                      {entry.title}
                    </span>
                  </div>
                  <div className="font-mono text-[11px] text-[var(--text-muted)]">
                    Deleted {formatTimestamp(entry.deletedAt, tz, df)}
                  </div>
                </div>

                <div className="flex items-center gap-1.5 shrink-0">
                  <Button
                    size="xs"
                    variant="secondary"
                    icon={<RotateCcw className="w-3.5 h-3.5" />}
                    onClick={async () => {
                      await restore.mutateAsync({ entityType: entry.entityType, id: entry.id });
                      pushToast({ title: `Restored "${entry.title}"`, variant: 'success' });
                    }}
                  >
                    Restore
                  </Button>
                  <Button
                    size="xs"
                    variant="danger"
                    onClick={() => setConfirmPerm(entry)}
                  >
                    Delete Forever
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        </Card>
      )}

      <ConfirmDialog
        open={confirmEmpty}
        onOpenChange={setConfirmEmpty}
        title="Empty Trash permanently?"
        description={`This will permanently erase all ${entries.length} item(s) in Trash, including binary file blobs. This cannot be undone.`}
        confirmLabel="Empty Trash"
        onConfirm={() => emptyTrash.mutate()}
      />

      <ConfirmDialog
        open={Boolean(confirmPerm)}
        onOpenChange={(val) => !val && setConfirmPerm(null)}
        title={`Permanently delete "${confirmPerm?.title}"?`}
        description="This action permanently removes the item from IndexedDB and cannot be undone."
        confirmLabel="Delete Forever"
        onConfirm={() => {
          if (confirmPerm) {
            permDelete.mutate({ entityType: confirmPerm.entityType, id: confirmPerm.id });
          }
        }}
      />
    </div>
  );
}
