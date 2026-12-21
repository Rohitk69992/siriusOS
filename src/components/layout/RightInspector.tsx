import { useEffect, useState, type MouseEvent } from 'react';
import {
  BookMarked,
  CheckCircle2,
  ExternalLink,
  FileText,
  Folder,
  FolderKanban,
  Inbox as InboxIcon,
  Link2,
  Sparkles,
  Timer,
  X,
} from 'lucide-react';
import { AnimatePresence, motion } from 'motion/react';
import { useQuery } from '@tanstack/react-query';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { matchRouteConfig } from '@/app/routeRegistry';
import { BacklinksPanel } from '@/components/shared/BacklinksPanel';
import { PriorityBadge, ResourceStatusBadge, TaskStatusBadge } from '@/components/shared/StatusBadge';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { useEffectiveMotion } from '@/hooks/useEffectiveMotion';
import {
  useUpdatePreferences,
  useWorkspaceMutation,
  useWorkspacePreferences,
  useWorkspaceSnapshot,
} from '@/hooks/useWorkspaceData';
import { convertInbox, loadResource } from '@/services/serverWorkspace';
import { serverMode, workspaceService } from '@/services/workspace';
import { request } from '@/services/workspaceApi';
import { useFocusStore } from '@/stores/useFocusStore';
import { useUIStore } from '@/stores/useUIStore';
import { MOTION_DURATIONS, MOTION_EASING } from '@/styles/motion';
import type { Note } from '@/types/domain';
import { compareDateKeys, formatTimestamp, getTodayDateKey } from '@/utils/dates';
import { formatBytes } from '@/utils/hash';

export function RightInspector() {
  const location = useLocation();
  const navigate = useNavigate();
  const { mode } = useEffectiveMotion();
  const inspectorOpen = useUIStore((s) => s.inspectorOpen);
  const inspectedItem = useUIStore((s) => s.inspectedItem);
  const setInspectorOpen = useUIStore((s) => s.setInspectorOpen);
  const inspectItem = useUIStore((s) => s.inspectItem);
  const contextRailWidth = useUIStore((s) => s.contextRailWidth);
  const setContextRailWidth = useUIStore((s) => s.setContextRailWidth);
  const setQuickCaptureOpen = useUIStore((s) => s.setQuickCaptureOpen);
  const pushToast = useUIStore((s) => s.pushToast);

  const [dragWidth, setDragWidth] = useState<number | null>(null);

  const { data: snapshot } = useWorkspaceSnapshot();
  const { data: prefs } = useWorkspacePreferences();
  const updatePrefs = useUpdatePreferences();

  const updateTask = useWorkspaceMutation(
    ({ id, status }: { id: string; status: 'todo' | 'done' }) =>
      workspaceService.updateTask(id, {
        status,
        completedAt: status === 'done' ? new Date().toISOString() : null,
      }),
  );

  const convertToNoteMut = useWorkspaceMutation(async (itemId: string) => {
    const item = snapshot?.inbox.find((i) => i.id === itemId);
    if (!item) return null;
    if (serverMode) {
      const res = await convertInbox({ id: itemId, targetType: 'note' });
      return res.convertedId;
    }
    const note = await workspaceService.createNote({
      title: item.title || 'Inbox Note',
      contentHtml: `<p>${item.content.replace(/</g, '&lt;').replace(/>/g, '&gt;')}</p>`,
      plainText: item.content,
      parentId: null,
      sortOrder: 0,
      collectionId: null,
      tagIds: [],
      linkedNoteIds: [],
      linkedResourceIds: [],
      linkedProjectIds: [],
      linkedTopicIds: [],
      attachmentIds: item.attachmentId ? [item.attachmentId] : [],
      revisions: [],
      favorite: false,
      pinned: false,
    });
    await workspaceService.updateInboxItem(itemId, {
      status: 'processed',
      convertedTo: { type: 'note', id: note.id },
    });
    return note.id;
  });

  const convertToTaskMut = useWorkspaceMutation(async (itemId: string) => {
    const item = snapshot?.inbox.find((i) => i.id === itemId);
    if (!item) return null;
    const today = getTodayDateKey(prefs?.timezone ?? 'Asia/Kolkata');
    if (serverMode) {
      const res = await convertInbox({
        id: itemId,
        targetType: 'task',
        dueDate: today,
        scheduledDate: today,
      });
      return res.convertedId;
    }
    const task = await workspaceService.createTask({
      title: item.title || item.content.slice(0, 70),
      description: item.content,
      status: 'todo',
      priority: 'medium',
      dueDate: today,
      scheduledDate: today,
      subtasks: [],
      dependencyIds: [],
      projectId: null,
      goalId: null,
      learningTopicId: null,
      resourceIds: [],
      noteIds: [],
      tagIds: [],
      recurrence: null,
      pinnedToday: false,
      sortOrder: 0,
    });
    await workspaceService.updateInboxItem(itemId, {
      status: 'processed',
      convertedTo: { type: 'task', id: task.id },
    });
    return task.id;
  });

  const focusActive = useFocusStore((s) => s.active);
  const focusTitle = useFocusStore((s) => s.title);
  const focusPhase = useFocusStore((s) => s.phase);

  const routeConfig = matchRouteConfig(location.pathname);

  const resourceId =
    serverMode && inspectorOpen && inspectedItem?.type === 'resource' ? inspectedItem.id : null;
  const resource = useQuery({
    queryKey: ['server', 'resource', resourceId],
    enabled: Boolean(resourceId),
    gcTime: 0,
    retry: false,
    queryFn: ({ signal }) => loadResource(resourceId!, signal),
  });

  const noteId =
    serverMode && inspectorOpen && inspectedItem?.type === 'note' ? inspectedItem.id : null;
  const detail = useQuery({
    queryKey: ['server', 'inspected-note', noteId],
    enabled: Boolean(noteId),
    retry: false,
    gcTime: 0,
    queryFn: ({ signal }) => request<Note>('notes/' + encodeURIComponent(noteId!), { signal }),
  });

  useEffect(() => {
    if (!inspectorOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && typeof window !== 'undefined' && window.innerWidth < 1024) {
        setInspectorOpen(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [inspectorOpen, setInspectorOpen]);

  const minWidth = 264;
  const maxWidth = 440;
  const clampWidth = (width: number) => Math.min(maxWidth, Math.max(minWidth, Math.round(width)));
  const widthPx = clampWidth(dragWidth ?? prefs?.utilityRailWidth ?? contextRailWidth ?? 328);
  const saveWidth = (width: number) => {
    const next = clampWidth(width);
    if (next === widthPx) return;
    setContextRailWidth(next);
    if (prefs) updatePrefs.mutate({ utilityRailWidth: next });
  };

  const startResizing = (e: MouseEvent) => {
    e.preventDefault();
    const startX = e.clientX;
    const initial = widthPx;
    let latestW = initial;
    const onMove = (ev: globalThis.MouseEvent) => {
      latestW = clampWidth(initial - (ev.clientX - startX));
      setDragWidth(latestW);
    };
    const onUp = () => {
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('mouseup', onUp);
      setDragWidth(null);
      saveWidth(latestW);
    };
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onUp);
  };

  const renderContextualFallback = () => {
    if (!snapshot) {
      return <p className="text-xs text-[var(--text-muted)]">Loading workspace context…</p>;
    }

    const cap = routeConfig?.contextCapability ?? 'none';

    if (cap === 'inbox') {
      const pending = snapshot.inbox.filter((i) => !i.deletedAt && i.status === 'unprocessed');
      const processedCount = snapshot.inbox.filter((i) => !i.deletedAt && i.status === 'processed').length;
      return (
        <div className="space-y-4">
          <div className="rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3 space-y-2">
            <div className="flex items-center justify-between text-xs">
              <span className="text-[var(--text-secondary)]">Unprocessed captures</span>
              <span className="font-mono font-semibold text-[var(--accent-starlight)] tabular-nums">
                {pending.length}
              </span>
            </div>
            <div className="flex items-center justify-between text-xs">
              <span className="text-[var(--text-secondary)]">Processed archive</span>
              <span className="font-mono text-[var(--text-muted)] tabular-nums">{processedCount}</span>
            </div>
          </div>

          {pending.length > 0 ? (
            <div className="space-y-2">
              <div className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[var(--text-muted)]">
                Quick Triage Queue
              </div>
              {pending.slice(0, 5).map((item) => (
                <div
                  key={item.id}
                  className="rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2.5 space-y-2"
                >
                  <button
                    type="button"
                    onClick={() => inspectItem({ type: 'inbox', id: item.id })}
                    className="text-left text-xs font-medium text-[var(--text-primary)] hover:text-[var(--accent-starlight)] line-clamp-2 cursor-pointer"
                  >
                    {item.title || item.content}
                  </button>
                  <div className="flex items-center gap-1.5">
                    <Button
                      size="xs"
                      variant="ghost"
                      onClick={async () => {
                        await convertToNoteMut.mutateAsync(item.id);
                        pushToast({ title: 'Converted capture to Note', variant: 'success' });
                      }}
                    >
                      To Note
                    </Button>
                    <Button
                      size="xs"
                      variant="ghost"
                      onClick={async () => {
                        await convertToTaskMut.mutateAsync(item.id);
                        pushToast({ title: 'Converted capture to Task', variant: 'success' });
                      }}
                    >
                      To Task
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="rounded-[var(--radius-sm)] border border-dashed border-[var(--border-primary)] p-3.5 text-xs text-[var(--text-secondary)] space-y-2">
              <p>Inbox is clear. Capture links, notes, or files anytime with Quick Capture.</p>
              <Button size="xs" variant="secondary" onClick={() => setQuickCaptureOpen(true)}>
                Open Quick Capture
              </Button>
            </div>
          )}
        </div>
      );
    }

    if (cap === 'tasks') {
      const openTasks = snapshot.tasks.filter((t) => !t.deletedAt && t.status !== 'done');
      const highPriority = openTasks.filter((t) => t.priority === 'urgent' || t.priority === 'high');
      return (
        <div className="space-y-4">
          <div className="rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3 flex items-center justify-between text-xs">
            <span className="text-[var(--text-secondary)]">Active open tasks</span>
            <span className="font-mono font-semibold text-[var(--text-primary)] tabular-nums">
              {openTasks.length}
            </span>
          </div>
          {highPriority.length > 0 && (
            <div className="space-y-2">
              <div className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[var(--text-muted)]">
                High Priority Queue
              </div>
              {highPriority.slice(0, 6).map((task) => (
                <div
                  key={task.id}
                  className="flex items-center justify-between gap-2 rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2.5 text-xs"
                >
                  <button
                    type="button"
                    onClick={() => inspectItem({ type: 'task', id: task.id })}
                    className="min-w-0 flex-1 text-left font-medium text-[var(--text-primary)] hover:text-[var(--accent-starlight)] truncate cursor-pointer"
                  >
                    {task.title}
                  </button>
                  <Button
                    size="xs"
                    variant="ghost"
                    aria-label={`Complete task ${task.title}`}
                    onClick={() => updateTask.mutate({ id: task.id, status: 'done' })}
                  >
                    <CheckCircle2 className="w-3.5 h-3.5 text-[var(--status-success)]" />
                  </Button>
                </div>
              ))}
            </div>
          )}
        </div>
      );
    }

    if (cap === 'notes') {
      const recentNotes = snapshot.notes
        .filter((n) => !n.deletedAt && !n.archivedAt)
        .slice(0, 6);
      return (
        <div className="space-y-4">
          <div className="rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3 flex items-center justify-between text-xs">
            <span className="text-[var(--text-secondary)]">Active notes</span>
            <span className="font-mono font-semibold text-[var(--accent-starlight)] tabular-nums">
              {snapshot.notes.filter((n) => !n.deletedAt).length}
            </span>
          </div>
          <div className="space-y-1.5">
            <div className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[var(--text-muted)]">
              Quick Jump Notes
            </div>
            {recentNotes.map((note) => (
              <Link
                key={note.id}
                to={`/knowledge/notes/${note.id}`}
                className="flex items-center gap-2 rounded-[var(--radius-xs)] px-2 py-1.5 text-xs text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]"
              >
                <FileText className="w-3.5 h-3.5 shrink-0 text-[var(--accent-starlight)]" />
                <span className="truncate">{note.title || 'Untitled note'}</span>
              </Link>
            ))}
          </div>
        </div>
      );
    }

    if (cap === 'library') {
      const files = snapshot.attachments.filter((a) => !a.deletedAt);
      const totalBytes = files.reduce((sum, f) => sum + f.sizeBytes, 0);
      const pdfs = files.filter((f) => f.fileKind === 'pdf');
      return (
        <div className="space-y-4">
          <div className="rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3 space-y-2 text-xs">
            <div className="flex justify-between">
              <span className="text-[var(--text-secondary)]">Stored files</span>
              <span className="font-mono font-semibold tabular-nums">{files.length}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-[var(--text-secondary)]">PDF documents</span>
              <span className="font-mono tabular-nums">{pdfs.length}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-[var(--text-secondary)]">Total size</span>
              <span className="font-mono tabular-nums">{formatBytes(totalBytes)}</span>
            </div>
          </div>
          {pdfs.slice(0, 5).map((pdf) => (
            <div
              key={pdf.id}
              onClick={() => inspectItem({ type: 'attachment', id: pdf.id })}
              className="rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2.5 text-xs space-y-1.5 cursor-pointer hover:border-[var(--border-active)]"
            >
              <div className="font-medium text-[var(--text-primary)] truncate">{pdf.name}</div>
              <div className="h-1.5 w-full rounded-full bg-[var(--bg-subtle)] overflow-hidden">
                <div
                  className="h-full bg-[var(--accent-vibrant)]"
                  style={{ width: `${pdf.readingProgressPct ?? 0}%` }}
                />
              </div>
              <div className="flex justify-between font-mono text-[10px] text-[var(--text-muted)]">
                <span>{pdf.readingProgressPct ?? 0}% read</span>
                <span>p.{pdf.lastReadPage ?? 1}</span>
              </div>
            </div>
          ))}
        </div>
      );
    }

    if (cap === 'focus') {
      return (
        <div className="space-y-4">
          <div className="rounded-[var(--radius-sm)] border border-[var(--accent-border)] bg-[var(--accent-soft)] p-3 space-y-1.5">
            <div className="flex items-center gap-2 text-xs font-medium text-[var(--accent-starlight)]">
              <Timer className="w-3.5 h-3.5" />
              <span>{focusActive ? `Active ${focusPhase} session` : 'Focus idle'}</span>
            </div>
            <p className="text-xs text-[var(--text-primary)]">{focusTitle}</p>
          </div>
        </div>
      );
    }

    const tz = prefs?.timezone ?? 'Asia/Kolkata';
    const todayKey = getTodayDateKey(tz);
    const dueRevisionsCount = snapshot.learningTracks.reduce(
      (sum, tr) =>
        tr.deletedAt
          ? sum
          : sum +
            tr.modules.reduce(
              (mSum, m) =>
                mSum +
                m.topics.filter(
                  (top) => top.nextRevisionDate && compareDateKeys(top.nextRevisionDate, todayKey) <= 0,
                ).length,
              0,
            ),
      0,
    );
    const activeProjects = snapshot.projects.filter((p) => !p.deletedAt && p.status === 'active');

    return (
      <div className="space-y-4">
        <div className="rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3 space-y-2 text-xs">
          <div className="flex justify-between">
            <span className="text-[var(--text-secondary)]">Active Projects</span>
            <span className="font-mono font-semibold tabular-nums">{activeProjects.length}</span>
          </div>
          <div className="flex justify-between">
            <span className="text-[var(--text-secondary)]">Due Revisions</span>
            <span className="font-mono font-semibold text-[var(--accent-starlight)] tabular-nums">
              {dueRevisionsCount}
            </span>
          </div>
          <div className="flex justify-between">
            <span className="text-[var(--text-secondary)]">Focus Status</span>
            <span className="font-mono text-[var(--text-muted)]">
              {focusActive ? 'Running' : 'Standby'}
            </span>
          </div>
        </div>
        <p className="text-xs text-[var(--text-muted)] leading-relaxed">
          Select Inspect on any note, resource, task, project, inbox capture, or document to examine
          its metadata, relationships, and backlinks here.
        </p>
        <div className="flex flex-wrap gap-1.5">
          <Button size="xs" variant="secondary" onClick={() => setQuickCaptureOpen(true)}>
            Quick Capture
          </Button>
          <Button size="xs" variant="ghost" onClick={() => setInspectorOpen(false)}>
            Collapse Rail
          </Button>
        </div>
      </div>
    );
  };

  const renderContent = () => {
    if (!inspectedItem) {
      return renderContextualFallback();
    }

    if (!snapshot) return null;
    const tz = prefs?.timezone ?? 'Asia/Kolkata';
    const df = prefs?.dateFormat ?? 'DD MMM YYYY';
    const tagsMap = new Map(snapshot.tags.map((t) => [t.id, t.name]));
    const colsMap = new Map(snapshot.collections.map((c) => [c.id, c.name]));

    if (inspectedItem.type === 'resource') {
      if (serverMode && resource.isLoading) {
        return <p className="text-xs text-[var(--text-muted)]">Loading resource…</p>;
      }
      const r = serverMode
        ? resource.data
        : snapshot.resources.find((x) => x.id === inspectedItem.id);
      if (!r) {
        return <p className="text-xs text-[var(--text-muted)]">Resource no longer available.</p>;
      }
      return (
        <div className="space-y-4">
          <div className="space-y-1.5">
            <Badge variant="accent">Resource · {r.sourcePlatform}</Badge>
            <h3 className="text-sm font-semibold text-[var(--text-primary)] leading-snug">
              {r.title}
            </h3>
            {r.url && (
              <a
                href={r.url}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 text-xs text-[var(--accent-starlight)] hover:underline break-all"
              >
                <ExternalLink className="w-3 h-3 shrink-0" />
                <span>{r.url}</span>
              </a>
            )}
          </div>

          <div className="flex flex-wrap gap-1.5">
            <ResourceStatusBadge status={r.status} />
            <PriorityBadge priority={r.priority} />
          </div>

          {(r.description || r.keyTakeaways) && (
            <div className="rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3 text-xs text-[var(--text-secondary)] space-y-1">
              <div className="font-medium text-[var(--text-primary)]">Notes & Takeaways</div>
              <p className="leading-relaxed">{r.keyTakeaways || r.description}</p>
            </div>
          )}

          <dl className="grid grid-cols-2 gap-2.5 text-xs rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3">
            <div>
              <dt className="text-[var(--text-muted)]">Type</dt>
              <dd className="font-medium text-[var(--text-primary)] capitalize">{r.contentType}</dd>
            </div>
            <div>
              <dt className="text-[var(--text-muted)]">Est. Read</dt>
              <dd className="font-mono text-[var(--text-primary)]">
                {r.estimatedMinutes ? `${r.estimatedMinutes} min` : '—'}
              </dd>
            </div>
            <div>
              <dt className="text-[var(--text-muted)]">Collection</dt>
              <dd className="text-[var(--text-primary)]">
                {r.collectionId ? colsMap.get(r.collectionId) ?? 'Unknown' : 'None'}
              </dd>
            </div>
            <div>
              <dt className="text-[var(--text-muted)]">Updated</dt>
              <dd className="font-mono text-[var(--text-primary)]">
                {formatTimestamp(r.updatedAt, tz, df)}
              </dd>
            </div>
          </dl>

          {r.tagIds.length > 0 && (
            <div className="flex flex-wrap gap-1">
              {r.tagIds.map((tid) => (
                <Badge key={tid} variant="neutral">
                  #{tagsMap.get(tid) ?? tid}
                </Badge>
              ))}
            </div>
          )}

          <Link
            to={`/knowledge/vault/${r.id}`}
            onClick={() => setInspectorOpen(false)}
            className="inline-flex items-center gap-1.5 text-xs font-medium text-[var(--accent-starlight)] hover:underline"
          >
            <BookMarked className="w-3.5 h-3.5" />
            <span>Open full resource detail →</span>
          </Link>

          <BacklinksPanel entityType="resource" entityId={r.id} />
        </div>
      );
    }

    if (inspectedItem.type === 'note') {
      if (serverMode && detail.isLoading) {
        return <p className="text-xs text-[var(--text-muted)]">Loading note…</p>;
      }
      const n = serverMode ? detail.data : snapshot.notes.find((x) => x.id === inspectedItem.id);
      if (!n) return <p className="text-xs text-[var(--text-muted)]">Note not found.</p>;
      return (
        <div className="space-y-4">
          <div className="space-y-1">
            <Badge variant="accent">Note</Badge>
            <h3 className="text-sm font-semibold text-[var(--text-primary)]">{n.title}</h3>
          </div>
          <p className="text-xs text-[var(--text-secondary)] leading-relaxed line-clamp-5">
            {n.plainText || 'Empty note page.'}
          </p>
          <dl className="grid grid-cols-2 gap-2.5 text-xs rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3">
            <div>
              <dt className="text-[var(--text-muted)]">Collection</dt>
              <dd className="text-[var(--text-primary)] flex items-center gap-1">
                <Folder className="w-3 h-3" />
                {n.collectionId ? colsMap.get(n.collectionId) ?? 'None' : 'None'}
              </dd>
            </div>
            <div>
              <dt className="text-[var(--text-muted)]">Revisions</dt>
              <dd className="font-mono text-[var(--text-primary)]">{n.revisions.length}</dd>
            </div>
          </dl>
          <Link
            to={`/knowledge/notes/${n.id}`}
            onClick={() => setInspectorOpen(false)}
            className="inline-flex items-center gap-1.5 text-xs font-medium text-[var(--accent-starlight)] hover:underline"
          >
            <FileText className="w-3.5 h-3.5" />
            <span>Open in Notes Editor →</span>
          </Link>

          {n.linkedResourceIds.length > 0 && (
            <div className="space-y-1.5 border-t border-[var(--border-subtle)] pt-3">
              <div className="text-[11px] font-medium text-[var(--text-muted)]">
                Linked Resources
              </div>
              {n.linkedResourceIds.map((rid) => {
                const target = snapshot.resources.find((r) => r.id === rid);
                if (!target) return null;
                return (
                  <Link
                    key={rid}
                    to={`/knowledge/vault/${rid}`}
                    className="flex items-center gap-1.5 text-xs text-[var(--accent-starlight)] hover:underline"
                  >
                    <Link2 className="w-3 h-3" />
                    <span className="truncate">{target.title}</span>
                  </Link>
                );
              })}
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
          <div className="space-y-1.5">
            <Badge variant="accent">Task</Badge>
            <h3 className="text-sm font-semibold text-[var(--text-primary)]">{t.title}</h3>
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            <TaskStatusBadge status={t.status} />
            <PriorityBadge priority={t.priority} />
          </div>
          <Button
            size="xs"
            variant={t.status === 'done' ? 'secondary' : 'primary'}
            onClick={() =>
              updateTask.mutate({ id: t.id, status: t.status === 'done' ? 'todo' : 'done' })
            }
          >
            {t.status === 'done' ? 'Reopen Task' : 'Mark Complete'}
          </Button>
          <dl className="space-y-2 text-xs rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3">
            <div className="flex justify-between">
              <dt className="text-[var(--text-muted)]">Due Date</dt>
              <dd className="font-mono text-[var(--text-primary)]">
                {t.dueDate ? formatTimestamp(t.dueDate, tz, df) : 'None'}
              </dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-[var(--text-muted)]">Project</dt>
              <dd className="text-[var(--text-primary)]">{proj?.name ?? 'Independent'}</dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-[var(--text-muted)]">Subtasks</dt>
              <dd className="font-mono text-[var(--text-primary)]">
                {t.subtasks.filter((s) => s.completed).length}/{t.subtasks.length}
              </dd>
            </div>
          </dl>
          {t.description && (
            <p className="text-xs text-[var(--text-secondary)] leading-relaxed">{t.description}</p>
          )}
          <BacklinksPanel entityType="task" entityId={t.id} />
        </div>
      );
    }

    if (inspectedItem.type === 'attachment') {
      const a = snapshot.attachments.find((x) => x.id === inspectedItem.id);
      if (!a) return <p className="text-xs text-[var(--text-muted)]">File not found.</p>;
      return (
        <div className="space-y-4">
          <div className="space-y-1">
            <Badge variant="accent">{a.fileKind.toUpperCase()} File</Badge>
            <h3 className="text-sm font-semibold text-[var(--text-primary)] break-all">{a.name}</h3>
          </div>
          <dl className="space-y-2 text-xs rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3">
            <div className="flex justify-between">
              <dt className="text-[var(--text-muted)]">Size</dt>
              <dd className="font-mono text-[var(--text-primary)]">{formatBytes(a.sizeBytes)}</dd>
            </div>
            {a.fileKind === 'pdf' && (
              <div className="flex justify-between">
                <dt className="text-[var(--text-muted)]">Reading Progress</dt>
                <dd className="font-mono text-[var(--text-primary)]">
                  {a.readingProgressPct ?? 0}% (p.{a.lastReadPage ?? 1}
                  {a.totalPages ? `/${a.totalPages}` : ''})
                </dd>
              </div>
            )}
            <div className="flex justify-between gap-2">
              <dt className="text-[var(--text-muted)] shrink-0">SHA-256</dt>
              <dd className="font-mono text-[10px] text-[var(--text-secondary)] truncate">
                {a.contentHash}
              </dd>
            </div>
          </dl>
          <Link
            to={`/knowledge/library?item=${encodeURIComponent(a.id)}`}
            onClick={() => setInspectorOpen(false)}
            className="inline-flex items-center gap-1.5 text-xs font-medium text-[var(--accent-starlight)] hover:underline"
          >
            Open in Digital Library →
          </Link>
          <BacklinksPanel entityType="attachment" entityId={a.id} />
        </div>
      );
    }

    if (inspectedItem.type === 'project') {
      const p = snapshot.projects.find((x) => x.id === inspectedItem.id);
      if (!p) return null;
      const relatedTasks = snapshot.tasks.filter((t) => !t.deletedAt && t.projectId === p.id);
      return (
        <div className="space-y-4">
          <div className="space-y-1">
            <Badge variant="accent">Project · {p.status}</Badge>
            <h3 className="text-sm font-semibold text-[var(--text-primary)]">{p.name}</h3>
          </div>
          {p.description && (
            <p className="text-xs text-[var(--text-secondary)] leading-relaxed">{p.description}</p>
          )}
          <div className="rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3 space-y-2 text-xs">
            <div className="flex justify-between">
              <span className="text-[var(--text-muted)]">Milestones</span>
              <span className="font-mono tabular-nums">
                {p.milestones.filter((m) => m.completed).length}/{p.milestones.length}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-[var(--text-muted)]">Open Tasks</span>
              <span className="font-mono tabular-nums">
                {relatedTasks.filter((t) => t.status !== 'done').length}
              </span>
            </div>
          </div>
          <Link
            to={`/execution/projects/${p.id}`}
            onClick={() => setInspectorOpen(false)}
            className="inline-flex items-center gap-1.5 text-xs font-medium text-[var(--accent-starlight)] hover:underline"
          >
            <FolderKanban className="w-3.5 h-3.5" />
            <span>Open Project Workspace →</span>
          </Link>
          <BacklinksPanel entityType="project" entityId={p.id} />
        </div>
      );
    }

    if (inspectedItem.type === 'inbox') {
      const item = snapshot.inbox.find((x) => x.id === inspectedItem.id);
      if (!item) return <p className="text-xs text-[var(--text-muted)]">Inbox item not found.</p>;
      return (
        <div className="space-y-4">
          <div className="space-y-1">
            <Badge variant="accent">Inbox · {item.kind}</Badge>
            <h3 className="text-sm font-semibold text-[var(--text-primary)]">
              {item.title || 'Captured Item'}
            </h3>
          </div>
          <div className="rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3 text-xs text-[var(--text-secondary)] whitespace-pre-wrap break-words leading-relaxed">
            {item.content}
          </div>
          <div className="flex flex-wrap gap-2">
            <Button
              size="xs"
              variant="primary"
              onClick={async () => {
                const convertedId = await convertToNoteMut.mutateAsync(item.id);
                inspectItem(null);
                pushToast({ title: 'Converted to Note', variant: 'success' });
                if (convertedId) navigate(`/knowledge/notes/${convertedId}`);
              }}
            >
              Convert to Note
            </Button>
            <Button
              size="xs"
              variant="secondary"
              onClick={async () => {
                await convertToTaskMut.mutateAsync(item.id);
                inspectItem(null);
                pushToast({ title: 'Converted to Task', variant: 'success' });
              }}
            >
              Convert to Task
            </Button>
          </div>
          <Button size="xs" variant="ghost" onClick={() => inspectItem(null)}>
            Back to {routeConfig?.label ?? 'module'} context
          </Button>
        </div>
      );
    }

    return (
      <div className="space-y-3 text-xs text-[var(--text-secondary)]">
        <div className="flex items-center gap-1.5 text-[var(--text-primary)] font-medium">
          <FileText className="w-4 h-4 text-[var(--accent-starlight)]" />
          <span className="capitalize">{inspectedItem.type.replace('_', ' ')}</span>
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
            className="fixed inset-0 z-30 bg-[var(--bg-scrim)] backdrop-blur-[2px] lg:hidden"
            onClick={() => setInspectorOpen(false)}
            aria-hidden="true"
          />
          <motion.aside
            key="inspector-panel"
            aria-label="Contextual inspector"
            style={{ width: `${widthPx}px` }}
            initial={
              mode === 'full'
                ? { opacity: 0, x: 20 }
                : mode === 'reduced'
                  ? { opacity: 0 }
                  : false
            }
            animate={{ opacity: 1, x: 0 }}
            exit={mode === 'full' ? { opacity: 0, x: 20 } : { opacity: 0 }}
            transition={{
              duration:
                mode === 'off'
                  ? 0
                  : mode === 'reduced'
                    ? MOTION_DURATIONS.micro
                    : MOTION_DURATIONS.panel,
              ease: MOTION_EASING.out,
            }}
            className="fixed right-0 top-[52px] bottom-0 z-40 max-w-[92vw] lg:relative lg:inset-auto lg:z-auto lg:h-[calc(100vh-68px)] lg:m-2 lg:ml-0 lg:rounded-[var(--radius-lg)] border-l lg:border border-[var(--border-subtle)] celestial-surface-panel shadow-[var(--shadow-md)] flex flex-col shrink-0 overflow-hidden"
          >
            {/* Desktop resize edge */}
            <div
              role="separator"
              aria-orientation="vertical"
              aria-label="Resize context rail"
              tabIndex={0}
              aria-valuemin={minWidth}
              aria-valuemax={maxWidth}
              aria-valuenow={widthPx}
              aria-valuetext={`${widthPx} pixels`}
              onKeyDown={(event) => {
                if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
                event.preventDefault();
                if (event.repeat) return;
                if (event.key === 'Home') saveWidth(minWidth);
                else if (event.key === 'End') saveWidth(maxWidth);
                else saveWidth(widthPx + (event.key === 'ArrowLeft' ? 16 : -16));
              }}
              onMouseDown={startResizing}
              className="hidden lg:block absolute left-0 top-0 bottom-0 w-1 cursor-col-resize hover:bg-[var(--accent-vibrant)]/50 focus-visible:bg-[var(--accent-starlight)] transition-colors"
            />

            <div className="flex items-center justify-between gap-2 px-4 py-3 border-b border-[var(--border-subtle)]/80 shrink-0">
              <div className="flex items-center gap-2 min-w-0">
                {inspectedItem?.type === 'inbox' ? (
                  <InboxIcon className="w-3.5 h-3.5 text-[var(--accent-starlight)] shrink-0" />
                ) : (
                  <Sparkles className="w-3.5 h-3.5 text-[var(--accent-starlight)] shrink-0" />
                )}
                <span className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[var(--text-secondary)] truncate">
                  {inspectedItem
                    ? `${inspectedItem.type.replace('_', ' ')} Context`
                    : `${routeConfig?.label ?? 'Workspace'} Context`}
                </span>
              </div>
              <div className="flex items-center gap-1 shrink-0">
                {inspectedItem && (
                  <button
                    type="button"
                    onClick={() => inspectItem(null)}
                    className="rounded-[var(--radius-xs)] px-1.5 py-0.5 text-[10.5px] text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
                  >
                    Overview
                  </button>
                )}
                <button
                  type="button"
                  aria-label="Close inspector"
                  onClick={() => setInspectorOpen(false)}
                  className="rounded-[var(--radius-xs)] p-1 text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>

            <div className="flex-1 overflow-y-auto p-4">{renderContent()}</div>
          </motion.aside>
        </>
      )}
    </AnimatePresence>
  );
}
