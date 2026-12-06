import { useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  ArrowDown,
  ArrowUp,
  BookOpen,
  Calendar as CalendarIcon,
  Clock,
  Eye,
  EyeOff,
  FileText,
  FolderKanban,
  LayoutGrid,
  Pin,
  Plus,
  RotateCcw,
  SlidersHorizontal,
  Sparkles,
} from 'lucide-react';
import {
  useUpdatePreferences,
  useWorkspaceMutation,
  useWorkspacePreferences,
  useWorkspaceSnapshot,
} from '@/hooks/useWorkspaceData';
import { workspaceService } from '@/services/mock/mockWorkspaceService';
import { DEFAULT_DASHBOARD_WIDGETS } from '@/storage/migrations';
import { useUIStore } from '@/stores/useUIStore';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { Checkbox } from '@/components/ui/Primitives';
import { Skeleton } from '@/components/ui/Feedback';
import { PriorityBadge } from '@/components/shared/StatusBadge';
import {
  addDaysToDateKey,
  compareDateKeys,
  formatDateKey,
  getGreetingForTimezone,
  getTodayDateKey,
  isOverdueDateKey,
} from '@/utils/dates';
import { calculateProjectProgress, calculateTrackProgress } from '@/utils/progress';
import { TaskModal } from '@/features/tasks/TaskModal';

export function HomePage() {
  const navigate = useNavigate();
  const { data: snapshot, isLoading } = useWorkspaceSnapshot();
  const { data: prefs } = useWorkspacePreferences();
  const updatePrefs = useUpdatePreferences();
  const setQuickCaptureOpen = useUIStore((s) => s.setQuickCaptureOpen);
  const inspectItem = useUIStore((s) => s.inspectItem);

  const [quickTaskTitle, setQuickTaskTitle] = useState('');
  const [customizing, setCustomizing] = useState(false);
  const [taskModalOpen, setTaskModalOpen] = useState(false);

  const createTask = useWorkspaceMutation((payload: Parameters<typeof workspaceService.createTask>[0]) =>
    workspaceService.createTask(payload),
  );
  const updateTask = useWorkspaceMutation(
    ({ id, patch }: { id: string; patch: Parameters<typeof workspaceService.updateTask>[1] }) =>
      workspaceService.updateTask(id, patch),
  );

  const tz = prefs?.timezone ?? 'Asia/Kolkata';
  const df = prefs?.dateFormat ?? 'DD MMM YYYY';
  const todayKey = getTodayDateKey(tz);
  const nextWeekKey = addDaysToDateKey(todayKey, 7);

  const widgets = useMemo(() => {
    const list = prefs?.dashboardWidgets ?? DEFAULT_DASHBOARD_WIDGETS;
    return [...list].sort((a, b) => a.order - b.order);
  }, [prefs?.dashboardWidgets]);

  if (isLoading || !snapshot) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-16 w-full" />
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <Skeleton className="h-64" />
          <Skeleton className="h-64" />
        </div>
      </div>
    );
  }

  const activeTasks = snapshot.tasks.filter((t) => !t.deletedAt && !t.archivedAt);
  const openTasks = activeTasks.filter((t) => t.status !== 'done');
  const pinnedPriorities = openTasks.filter((t) => t.pinnedToday).slice(0, 3);
  const overdueTasks = openTasks.filter((t) => isOverdueDateKey(t.dueDate, todayKey));
  const todayTasks = openTasks.filter(
    (t) =>
      !t.pinnedToday &&
      (t.dueDate === todayKey || t.scheduledDate === todayKey),
  );

  const recentResources = snapshot.resources
    .filter((r) => !r.deletedAt && !r.archivedAt)
    .sort((a, b) => b.updatedAt.localeCompare(a.updatedAt))
    .slice(0, 5);

  const recentNotes = snapshot.notes
    .filter((n) => !n.deletedAt && !n.archivedAt)
    .sort((a, b) => b.updatedAt.localeCompare(a.updatedAt))
    .slice(0, 3);

  const activeProjects = snapshot.projects.filter(
    (p) => !p.deletedAt && !p.archivedAt && (p.status === 'active' || p.status === 'planning'),
  );

  const activeTracks = snapshot.learningTracks.filter((t) => !t.deletedAt && !t.archivedAt);

  const dueRevisions = activeTracks.flatMap((track) =>
    track.modules.flatMap((mod) =>
      mod.topics
        .filter((topic) => topic.nextRevisionDate && compareDateKeys(topic.nextRevisionDate, nextWeekKey) <= 0)
        .map((topic) => ({
          id: topic.id,
          trackId: track.id,
          title: topic.title,
          trackName: track.name,
          date: topic.nextRevisionDate!,
        })),
    ),
  );

  const upcomingEvents = snapshot.calendarEvents
    .filter(
      (ev) =>
        !ev.deletedAt &&
        compareDateKeys(ev.date, todayKey) >= 0 &&
        compareDateKeys(ev.date, nextWeekKey) <= 0,
    )
    .sort((a, b) => compareDateKeys(a.date, b.date));

  const upcomingTasks = openTasks
    .filter(
      (t) =>
        t.dueDate &&
        compareDateKeys(t.dueDate, todayKey) >= 0 &&
        compareDateKeys(t.dueDate, nextWeekKey) <= 0,
    )
    .sort((a, b) => compareDateKeys(a.dueDate!, b.dueDate!));

  const handleQuickAddTask = async (e: React.FormEvent) => {
    e.preventDefault();
    const title = quickTaskTitle.trim();
    if (!title) return;
    await createTask.mutateAsync({
      title,
      description: '',
      status: 'todo',
      priority: 'medium',
      dueDate: todayKey,
      scheduledDate: todayKey,
      subtasks: [],
      dependencyIds: [],
      projectId: null,
      goalId: null,
      learningTopicId: null,
      resourceIds: [],
      noteIds: [],
      tagIds: [],
      pinnedToday: pinnedPriorities.length < 3,
      sortOrder: openTasks.length,
    });
    setQuickTaskTitle('');
  };

  const toggleWidgetVisibility = (widgetId: string) => {
    const next = widgets.map((w) => (w.id === widgetId ? { ...w, visible: !w.visible } : w));
    updatePrefs.mutate({ dashboardWidgets: next });
  };

  const moveWidget = (index: number, delta: -1 | 1) => {
    const target = index + delta;
    if (target < 0 || target >= widgets.length) return;
    const copy = [...widgets];
    const [moved] = copy.splice(index, 1);
    copy.splice(target, 0, moved);
    updatePrefs.mutate({
      dashboardWidgets: copy.map((w, idx) => ({ ...w, order: idx })),
    });
  };

  const renderWidget = (id: string) => {
    switch (id) {
      case 'priorities':
        return (
          <Card key={id} className="space-y-3">
            <div className="flex items-center justify-between gap-2">
              <div>
                <h2 className="text-[15px] font-semibold text-[var(--text-primary)]">
                  Today&apos;s Priorities
                </h2>
                <p className="text-xs text-[var(--text-muted)]">
                  {pinnedPriorities.length} pinned · {todayTasks.length} scheduled today ·{' '}
                  {overdueTasks.length} overdue
                </p>
              </div>
              <Link
                to="/execution/tasks"
                className="text-xs font-medium text-[var(--accent-primary)] hover:underline"
              >
                All tasks →
              </Link>
            </div>

            <form onSubmit={handleQuickAddTask} className="flex items-center gap-2">
              <input
                type="text"
                value={quickTaskTitle}
                onChange={(e) => setQuickTaskTitle(e.target.value)}
                placeholder="Quick add task for today…"
                aria-label="Quick add task for today"
                className="h-8 flex-1 rounded-[6px] border border-[var(--border-primary)] bg-[var(--bg-app)] px-2.5 text-[13px] text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:border-[var(--accent-primary)] focus:outline-none"
              />
              <Button
                type="submit"
                size="sm"
                variant="secondary"
                icon={<Plus className="w-3.5 h-3.5" />}
                disabled={!quickTaskTitle.trim() || createTask.isPending}
              >
                Add
              </Button>
            </form>

            {overdueTasks.length > 0 && (
              <div className="rounded-[6px] border border-[color-mix(in_srgb,var(--status-error)_35%,transparent)] bg-[var(--status-error-soft)] px-2.5 py-2 space-y-1">
                <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--status-error)]">
                  Overdue ({overdueTasks.length})
                </div>
                {overdueTasks.slice(0, 3).map((t) => (
                  <div key={t.id} className="flex items-center justify-between gap-2 text-xs">
                    <Checkbox
                      checked={t.status === 'done'}
                      onCheckedChange={(checked) =>
                        updateTask.mutate({ id: t.id, patch: { status: checked ? 'done' : 'todo' } })
                      }
                      label={t.title}
                    />
                    <span className="font-mono text-[11px] text-[var(--status-error)]">
                      {formatDateKey(t.dueDate, df)}
                    </span>
                  </div>
                ))}
              </div>
            )}

            <div className="space-y-1.5">
              {pinnedPriorities.length === 0 && todayTasks.length === 0 ? (
                <div className="rounded-[6px] border border-dashed border-[var(--border-primary)] bg-[var(--bg-subtle)] px-3 py-4 text-center space-y-2">
                  <p className="text-xs text-[var(--text-secondary)]">No tasks for today.</p>
                  <Button
                    size="xs"
                    variant="secondary"
                    icon={<Plus className="w-3 h-3" />}
                    onClick={() => setTaskModalOpen(true)}
                  >
                    Create task
                  </Button>
                </div>
              ) : (
                [...pinnedPriorities, ...todayTasks].map((task) => (
                  <div
                    key={task.id}
                    className="flex items-center justify-between gap-2 rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-2.5 py-2 hover:border-[var(--border-primary)]"
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      <Checkbox
                        checked={task.status === 'done'}
                        onCheckedChange={(checked) =>
                          updateTask.mutate({
                            id: task.id,
                            patch: { status: checked ? 'done' : 'todo' },
                          })
                        }
                        ariaLabel={`Mark "${task.title}" complete`}
                      />
                      <button
                        type="button"
                        onClick={() => inspectItem({ type: 'task', id: task.id })}
                        className="text-left text-[13px] font-medium text-[var(--text-primary)] hover:text-[var(--accent-primary)] truncate cursor-pointer"
                      >
                        {task.title}
                      </button>
                    </div>
                    <div className="flex items-center gap-1.5 shrink-0">
                      {task.pinnedToday && (
                        <Pin className="w-3 h-3 text-[var(--accent-primary)]" aria-label="Pinned priority" />
                      )}
                      <PriorityBadge priority={task.priority} />
                    </div>
                  </div>
                ))
              )}
            </div>
          </Card>
        );

      case 'continue_reading':
        return (
          <Card key={id} className="space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-[15px] font-semibold text-[var(--text-primary)]">
                Continue Where You Left Off
              </h2>
              <Link
                to="/knowledge/notes"
                className="text-xs font-medium text-[var(--accent-primary)] hover:underline"
              >
                Notes →
              </Link>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              {recentNotes.length === 0 &&
                snapshot.attachments.filter((a) => !a.deletedAt && a.fileKind === 'pdf').length === 0 &&
                activeProjects.length === 0 && (
                  <div className="sm:col-span-2 rounded-[6px] border border-dashed border-[var(--border-primary)] bg-[var(--bg-subtle)] px-3 py-4 text-center space-y-2">
                    <p className="text-xs text-[var(--text-secondary)]">
                      No notes, documents, or active projects yet.
                    </p>
                    <div className="flex items-center justify-center gap-2">
                      <Button
                        size="xs"
                        variant="secondary"
                        onClick={() => navigate('/knowledge/notes?new=1')}
                      >
                        Create note
                      </Button>
                      <Button
                        size="xs"
                        variant="secondary"
                        onClick={() => navigate('/knowledge/library')}
                      >
                        Upload files
                      </Button>
                    </div>
                  </div>
                )}
              {recentNotes.map((note) => (
                <Link
                  key={note.id}
                  to={`/knowledge/notes/${note.id}`}
                  className="rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] p-2.5 hover:border-[var(--border-primary)] hover:bg-[var(--bg-hover)] transition-colors"
                >
                  <div className="flex items-center gap-1.5 text-[11px] font-mono text-[var(--text-muted)]">
                    <FileText className="w-3 h-3 text-[var(--accent-primary)]" />
                    NOTE
                  </div>
                  <div className="mt-1 text-[13px] font-medium text-[var(--text-primary)] truncate">
                    {note.title || 'Untitled note'}
                  </div>
                  <div className="text-[11.5px] text-[var(--text-muted)] truncate mt-0.5">
                    {note.plainText || 'Empty document'}
                  </div>
                </Link>
              ))}

              {snapshot.attachments
                .filter((a) => !a.deletedAt && a.fileKind === 'pdf')
                .slice(0, 1)
                .map((att) => (
                  <Link
                    key={att.id}
                    to={`/knowledge/library?item=${att.id}`}
                    className="rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] p-2.5 hover:border-[var(--border-primary)] hover:bg-[var(--bg-hover)] transition-colors"
                  >
                    <div className="flex items-center gap-1.5 text-[11px] font-mono text-[var(--text-muted)]">
                      <BookOpen className="w-3 h-3 text-[var(--status-info)]" />
                      PDF · Page {att.lastReadPage ?? 1}
                    </div>
                    <div className="mt-1 text-[13px] font-medium text-[var(--text-primary)] truncate">
                      {att.name}
                    </div>
                    <div className="text-[11.5px] text-[var(--text-muted)] mt-0.5">
                      Digital Library
                    </div>
                  </Link>
                ))}

              {activeProjects.slice(0, 2).map((proj) => {
                const prog = calculateProjectProgress(proj, snapshot.tasks);
                return (
                  <Link
                    key={proj.id}
                    to={`/execution/projects/${proj.id}`}
                    className="rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] p-2.5 hover:border-[var(--border-primary)] hover:bg-[var(--bg-hover)] transition-colors"
                  >
                    <div className="flex items-center justify-between text-[11px] font-mono text-[var(--text-muted)]">
                      <span className="inline-flex items-center gap-1">
                        <FolderKanban className="w-3 h-3 text-[var(--status-success)]" />
                        PROJECT
                      </span>
                      <span>{prog.percentage}%</span>
                    </div>
                    <div className="mt-1 text-[13px] font-medium text-[var(--text-primary)] truncate">
                      {proj.name}
                    </div>
                    <div className="text-[11.5px] text-[var(--text-muted)] truncate mt-0.5">
                      {prog.explanation}
                    </div>
                  </Link>
                );
              })}
            </div>
          </Card>
        );

      case 'recent_captures':
        return (
          <Card key={id} className="space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-[15px] font-semibold text-[var(--text-primary)]">
                Recently Captured Resources
              </h2>
              <Link
                to="/knowledge/vault"
                className="text-xs font-medium text-[var(--accent-primary)] hover:underline"
              >
                Knowledge Vault →
              </Link>
            </div>
            {recentResources.length === 0 ? (
              <div className="rounded-[6px] border border-dashed border-[var(--border-primary)] bg-[var(--bg-subtle)] px-3 py-4 text-center space-y-2">
                <p className="text-xs text-[var(--text-secondary)]">
                  Your resource library is empty.
                </p>
                <Button
                  size="xs"
                  variant="secondary"
                  icon={<Plus className="w-3 h-3" />}
                  onClick={() => navigate('/knowledge/vault?new=1')}
                >
                  Save resource
                </Button>
              </div>
            ) : (
              <ul className="divide-y divide-[var(--border-subtle)]">
                {recentResources.map((r) => (
                  <li key={r.id} className="py-2 first:pt-0 last:pb-0 flex items-center justify-between gap-3">
                    <div className="min-w-0">
                      <Link
                        to={`/knowledge/vault/${r.id}`}
                        className="text-[13px] font-medium text-[var(--text-primary)] hover:text-[var(--accent-primary)] truncate block"
                      >
                        {r.title}
                      </Link>
                      <span className="text-[11.5px] text-[var(--text-muted)]">
                        {r.sourcePlatform} · {r.contentType}
                      </span>
                    </div>
                    <Badge variant="neutral">{r.status.replace('_', ' ')}</Badge>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        );

      case 'upcoming_schedule':
        return (
          <Card key={id} className="space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-[15px] font-semibold text-[var(--text-primary)]">
                Upcoming Schedule &amp; Revisions
              </h2>
              <Link
                to="/execution/calendar"
                className="text-xs font-medium text-[var(--accent-primary)] hover:underline"
              >
                Calendar →
              </Link>
            </div>
            <div className="space-y-1.5">
              {upcomingEvents.map((ev) => (
                <div
                  key={ev.id}
                  className="flex items-center justify-between gap-2 rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-2.5 py-1.5 text-xs"
                >
                  <span className="inline-flex items-center gap-2 min-w-0">
                    <CalendarIcon className="w-3.5 h-3.5 text-[var(--accent-primary)] shrink-0" />
                    <span className="truncate font-medium text-[var(--text-primary)]">
                      {ev.title}
                    </span>
                  </span>
                  <span className="font-mono text-[11px] text-[var(--text-muted)] shrink-0">
                    {formatDateKey(ev.date, df)} {ev.startTime ?? ''}
                  </span>
                </div>
              ))}
              {dueRevisions.slice(0, 3).map((rev) => (
                <Link
                  key={rev.id}
                  to="/learning/revision"
                  className="flex items-center justify-between gap-2 rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-2.5 py-1.5 text-xs hover:bg-[var(--bg-hover)]"
                >
                  <span className="truncate text-[var(--text-primary)]">
                    Revise: <span className="font-medium">{rev.title}</span>
                  </span>
                  <Badge variant={compareDateKeys(rev.date, todayKey) <= 0 ? 'warning' : 'info'}>
                    {compareDateKeys(rev.date, todayKey) <= 0 ? 'Due' : formatDateKey(rev.date, df)}
                  </Badge>
                </Link>
              ))}
              {upcomingTasks.slice(0, 3).map((t) => (
                <div
                  key={t.id}
                  className="flex items-center justify-between gap-2 rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-2.5 py-1.5 text-xs"
                >
                  <span className="truncate text-[var(--text-secondary)]">Due: {t.title}</span>
                  <span className="font-mono text-[11px] text-[var(--text-muted)] shrink-0">
                    {formatDateKey(t.dueDate, df)}
                  </span>
                </div>
              ))}
              {upcomingEvents.length === 0 && dueRevisions.length === 0 && upcomingTasks.length === 0 && (
                <div className="rounded-[6px] border border-dashed border-[var(--border-primary)] bg-[var(--bg-subtle)] px-3 py-4 text-center space-y-2">
                  <p className="text-xs text-[var(--text-secondary)]">No scheduled events.</p>
                  <Button
                    size="xs"
                    variant="secondary"
                    onClick={() => navigate('/execution/calendar')}
                  >
                    Create event
                  </Button>
                </div>
              )}
            </div>
          </Card>
        );

      case 'progress_summary': {
        const doneCount = activeTasks.filter((t) => t.status === 'done').length;
        const taskCompletionPct =
          activeTasks.length === 0 ? 0 : Math.round((doneCount / activeTasks.length) * 100);
        return (
          <Card key={id} className="space-y-3 lg:col-span-2">
            <div className="flex items-center justify-between">
              <h2 className="text-[15px] font-semibold text-[var(--text-primary)]">
                Progress Summary (Derived from Live Records)
              </h2>
              <Link
                to="/insights/analytics"
                className="text-xs font-medium text-[var(--accent-primary)] hover:underline"
              >
                Full analytics →
              </Link>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div className="rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] p-3">
                <div className="text-xs text-[var(--text-muted)]">Task Execution</div>
                <div className="mt-1 flex items-baseline gap-2">
                  <span className="text-xl font-semibold font-mono text-[var(--text-primary)]">
                    {taskCompletionPct}%
                  </span>
                  <span className="text-xs text-[var(--text-secondary)]">
                    {doneCount} / {activeTasks.length} completed
                  </span>
                </div>
              </div>

              <div className="rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] p-3 space-y-1.5">
                <div className="text-xs text-[var(--text-muted)]">Active Projects</div>
                {activeProjects.length === 0 ? (
                  <p className="text-xs text-[var(--text-secondary)]">No active projects</p>
                ) : (
                  activeProjects.slice(0, 2).map((p) => {
                    const prog = calculateProjectProgress(p, snapshot.tasks);
                    return (
                      <div key={p.id} className="flex items-center justify-between text-xs">
                        <span className="truncate text-[var(--text-primary)]">{p.name}</span>
                        <span className="font-mono text-[var(--accent-primary)]">
                          {prog.percentage}%
                        </span>
                      </div>
                    );
                  })
                )}
              </div>

              <div className="rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] p-3 space-y-1.5">
                <div className="text-xs text-[var(--text-muted)]">Learning Tracks</div>
                {activeTracks.length === 0 ? (
                  <p className="text-xs text-[var(--text-secondary)]">No tracks started</p>
                ) : (
                  activeTracks.slice(0, 2).map((tr) => {
                    const tp = calculateTrackProgress(tr);
                    return (
                      <div key={tr.id} className="flex items-center justify-between text-xs">
                        <span className="truncate text-[var(--text-primary)]">{tr.name}</span>
                        <span className="font-mono text-[var(--status-success)]">
                          {tp.completionPct}% · L{tp.averageCompetency}
                        </span>
                      </div>
                    );
                  })
                )}
              </div>
            </div>
          </Card>
        );
      }

      default:
        return null;
    }
  };

  return (
    <div className="space-y-5">
      {/* Personalized header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-[var(--border-subtle)] pb-4">
        <div>
          <p className="text-xs font-mono text-[var(--text-muted)]">
            {formatDateKey(todayKey, df)} · {tz}
          </p>
          <h1 className="text-[24px] sm:text-[26px] font-semibold tracking-tight text-[var(--text-primary)] mt-0.5">
            {prefs?.ownerName?.trim()
              ? `${getGreetingForTimezone(tz)}, ${prefs.ownerName.trim()}`
              : getGreetingForTimezone(tz)}
          </h1>
          <p className="text-xs text-[var(--text-secondary)] mt-0.5">
            Capture → Organize → Learn → Execute → Review
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="primary"
            size="sm"
            icon={<Plus className="w-3.5 h-3.5" />}
            onClick={() => setQuickCaptureOpen(true)}
          >
            Quick Capture
          </Button>
          <Button
            variant="secondary"
            size="sm"
            icon={<Clock className="w-3.5 h-3.5" />}
            onClick={() => navigate('/execution/focus')}
          >
            Start Focus Session
          </Button>
          <Button
            variant="ghost"
            size="sm"
            icon={<SlidersHorizontal className="w-3.5 h-3.5" />}
            onClick={() => setCustomizing((v) => !v)}
          >
            {customizing ? 'Done' : 'Customize'}
          </Button>
        </div>
      </div>

      {/* Dashboard customization panel */}
      {customizing && (
        <Card elevated className="space-y-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 text-sm font-semibold text-[var(--text-primary)]">
              <LayoutGrid className="w-4 h-4 text-[var(--accent-primary)]" />
              Customize Command Centre Layout
            </div>
            <Button
              size="xs"
              variant="ghost"
              icon={<RotateCcw className="w-3.5 h-3.5" />}
              onClick={() =>
                updatePrefs.mutate({
                  dashboardWidgets: DEFAULT_DASHBOARD_WIDGETS.map((w) => ({ ...w })),
                })
              }
            >
              Restore Default Layout
            </Button>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
            {widgets.map((w, idx) => (
              <div
                key={w.id}
                className="flex items-center justify-between gap-2 rounded-[6px] border border-[var(--border-primary)] bg-[var(--bg-surface)] px-2.5 py-2 text-xs"
              >
                <span className="font-medium text-[var(--text-primary)] truncate">{w.title}</span>
                <div className="flex items-center gap-1 shrink-0">
                  <button
                    type="button"
                    aria-label={`Move ${w.title} up`}
                    disabled={idx === 0}
                    onClick={() => moveWidget(idx, -1)}
                    className="p-1 rounded hover:bg-[var(--bg-hover)] disabled:opacity-30 cursor-pointer"
                  >
                    <ArrowUp className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    aria-label={`Move ${w.title} down`}
                    disabled={idx === widgets.length - 1}
                    onClick={() => moveWidget(idx, 1)}
                    className="p-1 rounded hover:bg-[var(--bg-hover)] disabled:opacity-30 cursor-pointer"
                  >
                    <ArrowDown className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    aria-label={w.visible ? `Hide ${w.title}` : `Show ${w.title}`}
                    onClick={() => toggleWidgetVisibility(w.id)}
                    className="p-1 rounded hover:bg-[var(--bg-hover)] text-[var(--accent-primary)] cursor-pointer"
                  >
                    {w.visible ? <Eye className="w-3.5 h-3.5" /> : <EyeOff className="w-3.5 h-3.5" />}
                  </button>
                </div>
              </div>
            ))}
          </div>
        </Card>
      )}

      {/* Workspace stats ribbon (concise, derived) */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
        <Link
          to="/inbox"
          className="rounded-[8px] border border-[var(--border-primary)] bg-[var(--bg-surface)] px-3 py-2.5 hover:bg-[var(--bg-hover)] transition-colors"
        >
          <div className="text-[11.5px] text-[var(--text-muted)]">Inbox Queue</div>
          <div className="text-lg font-semibold font-mono text-[var(--text-primary)]">
            {snapshot.inbox.filter((i) => !i.deletedAt && i.status === 'unprocessed').length}
          </div>
        </Link>
        <Link
          to="/knowledge/vault"
          className="rounded-[8px] border border-[var(--border-primary)] bg-[var(--bg-surface)] px-3 py-2.5 hover:bg-[var(--bg-hover)] transition-colors"
        >
          <div className="text-[11.5px] text-[var(--text-muted)]">Vault Resources</div>
          <div className="text-lg font-semibold font-mono text-[var(--text-primary)]">
            {snapshot.resources.filter((r) => !r.deletedAt).length}
          </div>
        </Link>
        <Link
          to="/knowledge/notes"
          className="rounded-[8px] border border-[var(--border-primary)] bg-[var(--bg-surface)] px-3 py-2.5 hover:bg-[var(--bg-hover)] transition-colors"
        >
          <div className="text-[11.5px] text-[var(--text-muted)]">Notes</div>
          <div className="text-lg font-semibold font-mono text-[var(--text-primary)]">
            {snapshot.notes.filter((n) => !n.deletedAt).length}
          </div>
        </Link>
        <Link
          to="/learning/revision"
          className="rounded-[8px] border border-[var(--border-primary)] bg-[var(--bg-surface)] px-3 py-2.5 hover:bg-[var(--bg-hover)] transition-colors"
        >
          <div className="text-[11.5px] text-[var(--text-muted)]">Due Revisions</div>
          <div className="text-lg font-semibold font-mono text-[var(--text-primary)]">
            {dueRevisions.filter((r) => compareDateKeys(r.date, todayKey) <= 0).length}
          </div>
        </Link>
      </div>

      {/* Main customizable widgets grid */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {widgets.filter((w) => w.visible).map((w) => renderWidget(w.id))}
      </div>

      {widgets.every((w) => !w.visible) && (
        <Card className="text-center py-8 space-y-2">
          <Sparkles className="w-6 h-6 text-[var(--text-muted)] mx-auto" />
          <p className="text-sm text-[var(--text-secondary)]">All dashboard widgets are hidden.</p>
          <Button
            size="sm"
            variant="secondary"
            onClick={() =>
              updatePrefs.mutate({
                dashboardWidgets: DEFAULT_DASHBOARD_WIDGETS.map((w) => ({ ...w })),
              })
            }
          >
            Restore Default Widgets
          </Button>
        </Card>
      )}

      <TaskModal open={taskModalOpen} onOpenChange={setTaskModalOpen} />
    </div>
  );
}
