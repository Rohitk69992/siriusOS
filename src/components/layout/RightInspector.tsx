import { ExternalLink, FileText, Folder, Link2, X } from 'lucide-react';
import { AnimatePresence, motion } from 'motion/react';
import { Link } from 'react-router-dom';
import { BacklinksPanel } from '@/components/shared/BacklinksPanel';
import { PriorityBadge, ResourceStatusBadge, TaskStatusBadge } from '@/components/shared/StatusBadge';
import { Badge } from '@/components/ui/Badge';
import { useEffectiveMotion } from '@/hooks/useEffectiveMotion';
import { useWorkspacePreferences, useWorkspaceSnapshot } from '@/hooks/useWorkspaceData';
import { useQuery } from '@tanstack/react-query';
import { serverMode } from '@/services/workspace';
import { loadResource } from '@/services/serverWorkspace';
import { request } from '@/services/workspaceApi';
import type { Note } from '@/types/domain';
import { useUIStore } from '@/stores/useUIStore';
import { MOTION_DURATIONS, MOTION_EASING } from '@/styles/motion';
import { formatDateKey, formatTimestamp } from '@/utils/dates';
import { formatBytes } from '@/utils/hash';

export function RightInspector() {
  const { mode } = useEffectiveMotion();
  const inspectorOpen = useUIStore((s) => s.inspectorOpen);
  const inspectedItem = useUIStore((s) => s.inspectedItem);
  const setInspectorOpen = useUIStore((s) => s.setInspectorOpen);
  const { data: snapshot } = useWorkspaceSnapshot();
  const { data: prefs } = useWorkspacePreferences();

  const resourceId = serverMode && inspectorOpen && inspectedItem?.type === 'resource' ? inspectedItem.id : null;
  const resource = useQuery({
    queryKey:['server','resource',resourceId],enabled:!!resourceId,gcTime:0,retry:false,
    queryFn:({signal}) => loadResource(resourceId!,signal),
  });
  const noteId = serverMode && inspectorOpen && inspectedItem?.type === 'note' ? inspectedItem.id : null;
  const detail = useQuery({
    queryKey:['server','inspected-note',noteId], enabled:!!noteId, retry:false, gcTime:0,
    queryFn:({signal}) => request<Note>('notes/' + encodeURIComponent(noteId!), {signal}),
  });

  const tz = prefs?.timezone ?? 'Asia/Kolkata';
  const df = prefs?.dateFormat ?? 'DD MMM YYYY';

  const renderContent = () => {
    if (!snapshot || !inspectedItem) {
      return (
        <div className="space-y-3 text-xs text-[var(--text-secondary)]">
          <p className="text-[13px] font-medium text-[var(--text-primary)]">
            Contextual Inspector
          </p>
          <p>
            Select any resource, note, task, project, or file across SiriusOS to view its
            metadata, tags, linked entities, and incoming backlinks here without leaving your
            current page.
          </p>
          <div className="rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] p-2.5 text-[11.5px] text-[var(--text-muted)]">
            Tip: Press <kbd className="font-mono">Ctrl + I</kbd> anytime to toggle this panel.
          </div>
        </div>
      );
    }

    const tagsMap = new Map(snapshot.tags.map((t) => [t.id, t.name]));
    const colsMap = new Map(snapshot.collections.map((c) => [c.id, c.name]));

    if (inspectedItem.type === 'resource') {
      if (serverMode && resource.isLoading) return <p>Loading resource…</p>;
      const r = serverMode ? resource.data : snapshot.resources.find((x) => x.id === inspectedItem.id);
      if (!r) return <p className="text-xs text-[var(--text-muted)]">Resource no longer available.</p>;
      return (
        <div className="space-y-4">
          <div>
            <span className="text-[10.5px] font-mono uppercase text-[var(--text-muted)]">
              Resource · {r.sourcePlatform}
            </span>
            <h3 className="text-sm font-semibold text-[var(--text-primary)] mt-0.5">{r.title}</h3>
            <a
              href={r.url}
              target="_blank"
              rel="noopener noreferrer"
              className="mt-1 inline-flex items-center gap-1 text-xs text-[var(--accent-primary)] hover:underline break-all"
            >
              Open original URL <ExternalLink className="w-3 h-3 shrink-0" />
            </a>
          </div>

          <div className="flex flex-wrap gap-1.5">
            <ResourceStatusBadge status={r.status} />
            <PriorityBadge priority={r.priority} />
          </div>

          <dl className="grid grid-cols-2 gap-2 text-xs border-y border-[var(--border-subtle)] py-2.5">
            <div>
              <dt className="text-[var(--text-muted)]">Collection</dt>
              <dd className="text-[var(--text-primary)] font-medium">
                {r.collectionId ? (colsMap.get(r.collectionId) ?? 'Unassigned') : 'Unassigned'}
              </dd>
            </div>
            <div>
              <dt className="text-[var(--text-muted)]">Est. Time</dt>
              <dd className="text-[var(--text-primary)] font-mono">
                {r.estimatedMinutes ? `${r.estimatedMinutes}m` : '—'}
              </dd>
            </div>
            <div>
              <dt className="text-[var(--text-muted)]">Added</dt>
              <dd className="text-[var(--text-secondary)]">{formatTimestamp(r.createdAt, tz, df)}</dd>
            </div>
            <div>
              <dt className="text-[var(--text-muted)]">Updated</dt>
              <dd className="text-[var(--text-secondary)]">{formatTimestamp(r.updatedAt, tz, df)}</dd>
            </div>
          </dl>

          {r.tagIds.length > 0 && (
            <div className="space-y-1">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                Tags
              </div>
              <div className="flex flex-wrap gap-1">
                {r.tagIds.map((tid) => (
                  <Badge key={tid} variant="neutral">
                    #{tagsMap.get(tid) ?? tid}
                  </Badge>
                ))}
              </div>
            </div>
          )}

          {r.reasonForSaving && (
            <div className="space-y-1">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                Reason for Saving
              </div>
              <p className="text-xs text-[var(--text-secondary)]">{r.reasonForSaving}</p>
            </div>
          )}

          <Link
            to={`/knowledge/vault/${r.id}`}
            className="inline-flex items-center gap-1.5 text-xs font-medium text-[var(--accent-primary)] hover:underline"
          >
            Open full resource detail →
          </Link>

          <BacklinksPanel entityType="resource" entityId={r.id} />
        </div>
      );
    }

    if (inspectedItem.type === 'note') {
      if (serverMode && detail.isLoading) return <p>Loading note…</p>;
      const n = serverMode ? detail.data : snapshot.notes.find((x) => x.id === inspectedItem.id);
      if (!n) return <p className="text-xs text-[var(--text-muted)]">Note not found.</p>;
      return (
        <div className="space-y-4">
          <div>
            <span className="text-[10.5px] font-mono uppercase text-[var(--text-muted)]">Note</span>
            <h3 className="text-sm font-semibold text-[var(--text-primary)] mt-0.5">
              {n.title || 'Untitled note'}
            </h3>
          </div>
          <dl className="grid grid-cols-2 gap-2 text-xs border-y border-[var(--border-subtle)] py-2.5">
            <div>
              <dt className="text-[var(--text-muted)]">Collection</dt>
              <dd className="text-[var(--text-primary)]">
                {n.collectionId ? (colsMap.get(n.collectionId) ?? 'None') : 'None'}
              </dd>
            </div>
            <div>
              <dt className="text-[var(--text-muted)]">Revisions</dt>
              <dd className="text-[var(--text-primary)] font-mono">{n.revisions.length}</dd>
            </div>
            <div>
              <dt className="text-[var(--text-muted)]">Updated</dt>
              <dd className="text-[var(--text-secondary)]">{formatTimestamp(n.updatedAt, tz, df)}</dd>
            </div>
            <div>
              <dt className="text-[var(--text-muted)]">Words</dt>
              <dd className="text-[var(--text-secondary)] font-mono">
                {n.plainText ? n.plainText.split(/\s+/).filter(Boolean).length : 0}
              </dd>
            </div>
          </dl>

          {n.tagIds.length > 0 && (
            <div className="flex flex-wrap gap-1">
              {n.tagIds.map((tid) => (
                <Badge key={tid}>#{tagsMap.get(tid) ?? tid}</Badge>
              ))}
            </div>
          )}

          <BacklinksPanel entityType="note" entityId={n.id} />
        </div>
      );
    }

    if (inspectedItem.type === 'task') {
      const t = snapshot.tasks.find((x) => x.id === inspectedItem.id);
      if (!t) return <p className="text-xs text-[var(--text-muted)]">Task not found.</p>;
      const proj = t.projectId ? snapshot.projects.find((p) => p.id === t.projectId) : undefined;
      return (
        <div className="space-y-4">
          <div>
            <span className="text-[10.5px] font-mono uppercase text-[var(--text-muted)]">Task</span>
            <h3 className="text-sm font-semibold text-[var(--text-primary)] mt-0.5">{t.title}</h3>
          </div>
          <div className="flex flex-wrap gap-1.5">
            <TaskStatusBadge status={t.status} />
            <PriorityBadge priority={t.priority} />
          </div>
          <dl className="grid grid-cols-2 gap-2 text-xs border-y border-[var(--border-subtle)] py-2.5">
            <div>
              <dt className="text-[var(--text-muted)]">Due date</dt>
              <dd className="text-[var(--text-primary)] font-mono">{formatDateKey(t.dueDate, df)}</dd>
            </div>
            <div>
              <dt className="text-[var(--text-muted)]">Estimate</dt>
              <dd className="text-[var(--text-primary)] font-mono">
                {t.estimatedMinutes ? `${t.estimatedMinutes}m` : '—'}
              </dd>
            </div>
            <div className="col-span-2">
              <dt className="text-[var(--text-muted)]">Project</dt>
              <dd className="text-[var(--text-primary)]">
                {proj ? (
                  <Link
                    to={`/execution/projects/${proj.id}`}
                    className="inline-flex items-center gap-1 text-[var(--accent-primary)] hover:underline"
                  >
                    <Folder className="w-3 h-3" /> {proj.name}
                  </Link>
                ) : (
                  'Unassigned'
                )}
              </dd>
            </div>
          </dl>
          {t.description && <p className="text-xs text-[var(--text-secondary)]">{t.description}</p>}
          <BacklinksPanel entityType="task" entityId={t.id} />
        </div>
      );
    }

    if (inspectedItem.type === 'attachment') {
      const a = snapshot.attachments.find((x) => x.id === inspectedItem.id);
      if (!a) return <p className="text-xs text-[var(--text-muted)]">File not found.</p>;
      return (
        <div className="space-y-4">
          <div>
            <span className="text-[10.5px] font-mono uppercase text-[var(--text-muted)]">
              Digital Library · {a.fileKind}
            </span>
            <h3 className="text-sm font-semibold text-[var(--text-primary)] mt-0.5 break-all">
              {a.name}
            </h3>
          </div>
          <dl className="grid grid-cols-2 gap-2 text-xs border-y border-[var(--border-subtle)] py-2.5">
            <div>
              <dt className="text-[var(--text-muted)]">Size</dt>
              <dd className="font-mono text-[var(--text-primary)]">{formatBytes(a.sizeBytes)}</dd>
            </div>
            <div>
              <dt className="text-[var(--text-muted)]">MIME</dt>
              <dd className="font-mono text-[var(--text-secondary)] truncate">{a.mimeType}</dd>
            </div>
            {a.totalPages && (
              <div>
                <dt className="text-[var(--text-muted)]">PDF Progress</dt>
                <dd className="font-mono text-[var(--text-primary)]">
                  Page {a.lastReadPage ?? 1} / {a.totalPages}
                </dd>
              </div>
            )}
            <div className="col-span-2">
              <dt className="text-[var(--text-muted)]">SHA-256 Digest</dt>
              <dd className="font-mono text-[10.5px] text-[var(--text-muted)] break-all">
                {a.contentHash}
              </dd>
            </div>
          </dl>
          <BacklinksPanel entityType="attachment" entityId={a.id} />
        </div>
      );
    }

    if (inspectedItem.type === 'project') {
      const p = snapshot.projects.find((x) => x.id === inspectedItem.id);
      if (!p) return null;
      return (
        <div className="space-y-4">
          <div>
            <span className="text-[10.5px] font-mono uppercase text-[var(--text-muted)]">
              Project · {p.category}
            </span>
            <h3 className="text-sm font-semibold text-[var(--text-primary)] mt-0.5">{p.name}</h3>
          </div>
          <p className="text-xs text-[var(--text-secondary)]">{p.description}</p>
          <BacklinksPanel entityType="project" entityId={p.id} />
        </div>
      );
    }

    return (
      <div className="space-y-3 text-xs text-[var(--text-secondary)]">
        <div className="flex items-center gap-1.5 text-[var(--text-primary)] font-medium">
          <FileText className="w-4 h-4" />
          <span>{inspectedItem.type}</span>
        </div>
        <BacklinksPanel entityType={inspectedItem.type} entityId={inspectedItem.id} />
      </div>
    );
  };

  return (
    <AnimatePresence initial={false}>
      {inspectorOpen && (
        <>
          <motion.div
            key="inspector-backdrop"
            initial={mode === 'off' ? false : { opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: mode === 'off' ? 0 : MOTION_DURATIONS.base }}
            className="fixed inset-0 z-30 bg-black/45 lg:hidden"
            onClick={() => setInspectorOpen(false)}
            aria-hidden="true"
          />
          <motion.aside
            key="inspector-panel"
            aria-label="Contextual inspector"
            initial={mode === 'full' ? { opacity: 0, x: 18 } : mode === 'reduced' ? { opacity: 0 } : false}
            animate={{ opacity: 1, x: 0 }}
            exit={mode === 'full' ? { opacity: 0, x: 18 } : { opacity: 0 }}
            transition={{
              duration: mode === 'off' ? 0 : MOTION_DURATIONS.panel,
              ease: MOTION_EASING.out,
            }}
            className="fixed right-0 top-11 bottom-0 z-40 w-[min(316px,92vw)] lg:static lg:z-auto lg:w-[var(--inspector-width)] border-l border-[var(--border-subtle)] bg-[var(--bg-surface)] flex flex-col shrink-0"
          >
            <div className="flex h-10 items-center justify-between border-b border-[var(--border-subtle)] px-3.5 shrink-0">
              <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-[var(--text-primary)]">
                <Link2 className="w-3.5 h-3.5 text-[var(--accent-primary)]" aria-hidden="true" />
                Inspector
              </span>
              <button
                type="button"
                aria-label="Close inspector"
                onClick={() => setInspectorOpen(false)}
                className="rounded-[5px] p-1 text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
            <div className="flex-1 overflow-y-auto p-3.5">{renderContent()}</div>
          </motion.aside>
        </>
      )}
    </AnimatePresence>
  );
}
