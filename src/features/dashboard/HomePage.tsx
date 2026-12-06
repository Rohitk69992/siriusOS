import { useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { AnimatePresence, motion } from 'motion/react';
import {
  ArrowDown,
  ArrowUp,
  ArrowUpRight,
  BookOpen,
  Calendar as CalendarIcon,
  Clock,
  Eye,
  EyeOff,
  FileText,
  FolderKanban,
  Github,
  Globe,
  Linkedin,
  Pin,
  Plus,
  RotateCcw,
  SlidersHorizontal,
  Youtube,
} from 'lucide-react';
import { SiriusCelestialMark } from '@/components/shared/SiriusCelestialMark';
import { useEffectiveMotion } from '@/hooks/useEffectiveMotion';
import { MOTION_DURATIONS, MOTION_EASING, MOTION_SPRINGS } from '@/styles/motion';
import {
  useUpdatePreferences,
  useWorkspaceMutation,
  useWorkspacePreferences,
  useWorkspaceSnapshot,
} from '@/hooks/useWorkspaceData';
import { workspaceService } from '@/services/mock/mockWorkspaceService';
import { DEFAULT_DASHBOARD_WIDGETS } from '@/storage/migrations';
import { useUIStore } from '@/stores/useUIStore';
import { Button } from '@/components/ui/Button';
import { Checkbox } from '@/components/ui/Primitives';
import { Skeleton } from '@/components/ui/Feedback';
import {
  ContentSection,
  ContextualActions,
  InlineMetric,
  ItemRow,
  MinimalEmptyState,
  PageHeader,
  SectionDivider,
} from '@/components/ui/WorkspacePrimitives';
import { PriorityBadge } from '@/components/shared/StatusBadge';
import { TaskModal } from '@/features/tasks/TaskModal';
import type { SourcePlatform } from '@/types/domain';
import {
  addDaysToDateKey,
  compareDateKeys,
  formatDateKey,
  getGreetingForTimezone,
  getTodayDateKey,
  isOverdueDateKey,
} from '@/utils/dates';
import { calculateProjectProgress, calculateTrackProgress } from '@/utils/progress';

function PlatformIcon({ platform }: { platform: SourcePlatform }) {
  switch (platform) {
    case 'youtube':
      return <Youtube className="w-4 h-4 text-[var(--status-error)] shrink-0" />;
    case 'github':
      return <Github className="w-4 h-4 text-[var(--text-secondary)] shrink-0" />;
    case 'linkedin':
      return <Linkedin className="w-4 h-4 text-[var(--status-info)] shrink-0" />;
    case 'arxiv':
    case 'docs':
      return <FileText className="w-4 h-4 text-[var(--accent-primary)] shrink-0" />;
    default:
      return <Globe className="w-4 h-4 text-[var(--text-muted)] shrink-0" />;
  }
}

function formatResourceMeta(platform: string, contentType: string, status: string): string {
  const p = platform.toLowerCase();
  const c = contentType.toLowerCase();
  const typeLabel = p === c ? platform : `${platform} · ${contentType}`;
  return `${typeLabel} · ${status.replace('_', ' ')}`;
}

export function HomePage() {
  const navigate = useNavigate();
  const { data: snapshot, isLoading } = useWorkspaceSnapshot();
  const { data: prefs } = useWorkspacePreferences();
  const updatePrefs = useUpdatePreferences();
  const inspectItem = useUIStore((s) => s.inspectItem);
  const { ambientEffects } = useEffectiveMotion();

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
      <div className="space-y-6">
        <Skeleton className="h-12 w-72" />
        <Skeleton className="h-40 w-full" />
        <Skeleton className="h-40 w-full" />
      </div>
    );
  }

  const activeTasks = snapshot.tasks.filter((t) => !t.deletedAt && !t.archivedAt);
  const openTasks = activeTasks.filter((t) => t.status !== 'done');
  const pinnedPriorities = openTasks.filter((t) => t.pinnedToday).slice(0, 3);
  const overdueTasks = openTasks.filter((t) => isOverdueDateKey(t.dueDate, todayKey));
  const todayTasks = openTasks.filter(
    (t) => !t.pinnedToday && (t.dueDate === todayKey || t.scheduledDate === todayKey),
  );

  const recentResources = snapshot.resources
    .filter((r) => !r.deletedAt && !r.archivedAt)
    .sort((a, b) => b.updatedAt.localeCompare(a.updatedAt))
    .slice(0, 5);

  const recentNotes = snapshot.notes
    .filter((n) => !n.deletedAt && !n.archivedAt)
    .sort((a, b) => b.updatedAt.localeCompare(a.updatedAt))
    .slice(0, 4);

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

  const renderSection = (id: string) => {
    switch (id) {
      case 'priorities': {
        const displayTasks = [...overdueTasks, ...pinnedPriorities, ...todayTasks];
        return (
          <ContentSection
            key={id}
            title="Today's Priorities"
            count={displayTasks.length}
            action={
              <Link
                to="/execution/tasks"
                className="text-[12.5px] text-[var(--text-muted)] hover:text-[var(--text-primary)] transition-colors"
              >
                All tasks →
              </Link>
            }
          >
            {displayTasks.length === 0 ? (
              <MinimalEmptyState
                title="No tasks for today."
                action={
                  <button
                    type="button"
                    onClick={() => setTaskModalOpen(true)}
                    className="inline-flex items-center gap-1 text-[12.5px] font-medium text-[var(--accent-primary)] hover:underline cursor-pointer"
                  >
                    <Plus className="w-3.5 h-3.5" /> Create task
                  </button>
                }
              />
            ) : (
              <div>
                {displayTasks.map((task) => {
                  const isOverdue = isOverdueDateKey(task.dueDate, todayKey);
                  return (
                    <ItemRow
                      key={task.id}
                      actions={
                        <ContextualActions
                          primary={
                            <div className="flex items-center gap-1.5">
                              {isOverdue && (
                                <span className="text-[11px] font-mono text-[var(--status-error)]">
                                  Overdue {formatDateKey(task.dueDate, df)}
                                </span>
                              )}
                              {task.pinnedToday && (
                                <Pin
                                  className="w-3 h-3 text-[var(--accent-primary)]"
                                  aria-label="Pinned priority"
                                />
                              )}
                              <PriorityBadge priority={task.priority} />
                            </div>
                          }
                          overflow={[
                            {
                              label: 'Inspect details',
                              onSelect: () => inspectItem({ type: 'task', id: task.id }),
                            },
                            {
                              label: task.pinnedToday ? 'Unpin from Today' : 'Pin to Today',
                              onSelect: () =>
                                updateTask.mutate({
                                  id: task.id,
                                  patch: { pinnedToday: !task.pinnedToday },
                                }),
                            },
                          ]}
                        />
                      }
                    >
                      <div className="flex items-center gap-2.5 min-w-0">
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
                          className="text-left text-[14px] text-[var(--text-primary)] hover:text-[var(--accent-primary)] truncate cursor-pointer"
                        >
                          {task.title}
                        </button>
                      </div>
                    </ItemRow>
                  );
                })}
              </div>
            )}

            <form
              onSubmit={handleQuickAddTask}
              className="flex items-center gap-2 pt-1 border-b border-transparent focus-within:border-[var(--border-primary)] transition-colors"
            >
              <Plus className="w-3.5 h-3.5 text-[var(--text-muted)] shrink-0" />
              <input
                type="text"
                value={quickTaskTitle}
                onChange={(e) => setQuickTaskTitle(e.target.value)}
                placeholder="Add a task for today…"
                aria-label="Quick add task for today"
                className="h-8 flex-1 bg-transparent text-[13.5px] text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:outline-none"
              />
              {quickTaskTitle.trim() && (
                <Button
                  type="submit"
                  size="xs"
                  variant="ghost"
                  disabled={createTask.isPending}
                >
                  Add
                </Button>
              )}
            </form>
          </ContentSection>
        );
      }

      case 'continue_reading': {
        const pdfs = snapshot.attachments
          .filter((a) => !a.deletedAt && a.fileKind === 'pdf')
          .slice(0, 2);
        const hasItems =
          recentNotes.length > 0 || pdfs.length > 0 || activeProjects.length > 0;

        return (
          <ContentSection
            key={id}
            title="Continue Where You Left Off"
            action={
              <Link
                to="/knowledge/notes"
                className="text-[12.5px] text-[var(--text-muted)] hover:text-[var(--text-primary)] transition-colors"
              >
                Notes →
              </Link>
            }
          >
            {!hasItems ? (
              <MinimalEmptyState
                title="No recent notes, documents, or projects."
                action={
                  <div className="flex items-center gap-3 text-[12.5px]">
                    <button
                      type="button"
                      onClick={() => navigate('/knowledge/notes?new=1')}
                      className="text-[var(--accent-primary)] font-medium hover:underline cursor-pointer"
                    >
                      + Create note
                    </button>
                    <button
                      type="button"
                      onClick={() => navigate('/knowledge/library')}
                      className="text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:underline cursor-pointer"
                    >
                      Upload files
                    </button>
                  </div>
                }
              />
            ) : (
              <div>
                {recentNotes.map((note) => (
                  <ItemRow key={`note-${note.id}`}>
                    <Link
                      to={`/knowledge/notes/${note.id}`}
                      className="flex items-center justify-between gap-3"
                    >
                      <span className="flex items-center gap-2.5 min-w-0">
                        <FileText className="w-4 h-4 text-[var(--accent-primary)] shrink-0" />
                        <span className="text-[14px] text-[var(--text-primary)] truncate">
                          {note.title || 'Untitled note'}
                        </span>
                      </span>
                      <span className="flex items-center gap-2 text-[12px] text-[var(--text-muted)] shrink-0">
                        <span>Note</span>
                        <ArrowUpRight className="w-3.5 h-3.5 opacity-60" />
                      </span>
                    </Link>
                  </ItemRow>
                ))}
                {pdfs.map((att) => (
                  <ItemRow key={`pdf-${att.id}`}>
                    <Link
                      to={`/knowledge/library?item=${att.id}`}
                      className="flex items-center justify-between gap-3"
                    >
                      <span className="flex items-center gap-2.5 min-w-0">
                        <BookOpen className="w-4 h-4 text-[var(--status-info)] shrink-0" />
                        <span className="text-[14px] text-[var(--text-primary)] truncate">
                          {att.name}
                        </span>
                      </span>
                      <span className="flex items-center gap-2 text-[12px] font-mono text-[var(--text-muted)] shrink-0">
                        <span>p.{att.lastReadPage ?? 1}</span>
                        <ArrowUpRight className="w-3.5 h-3.5 opacity-60" />
                      </span>
                    </Link>
                  </ItemRow>
                ))}
                {activeProjects.slice(0, 3).map((proj) => {
                  const prog = calculateProjectProgress(proj, snapshot.tasks);
                  return (
                    <ItemRow key={`proj-${proj.id}`}>
                      <Link
                        to={`/execution/projects/${proj.id}`}
                        className="flex items-center justify-between gap-3"
                      >
                        <span className="flex items-center gap-2.5 min-w-0">
                          <FolderKanban className="w-4 h-4 text-[var(--status-success)] shrink-0" />
                          <span className="text-[14px] text-[var(--text-primary)] truncate">
                            {proj.name}
                          </span>
                        </span>
                        <span className="flex items-center gap-2 text-[12px] font-mono text-[var(--text-muted)] shrink-0">
                          <span>{prog.percentage}%</span>
                          <ArrowUpRight className="w-3.5 h-3.5 opacity-60" />
                        </span>
                      </Link>
                    </ItemRow>
                  );
                })}
              </div>
            )}
          </ContentSection>
        );
      }

      case 'recent_captures':
        return (
          <ContentSection
            key={id}
            title="Recently Captured Resources"
            count={recentResources.length}
            action={
              <Link
                to="/knowledge/vault"
                className="text-[12.5px] text-[var(--text-muted)] hover:text-[var(--text-primary)] transition-colors"
              >
                Knowledge Vault →
              </Link>
            }
          >
            {recentResources.length === 0 ? (
              <MinimalEmptyState
                title="Your resource library is empty."
                action={
                  <button
                    type="button"
                    onClick={() => navigate('/knowledge/vault?new=1')}
                    className="inline-flex items-center gap-1 text-[12.5px] font-medium text-[var(--accent-primary)] hover:underline cursor-pointer"
                  >
                    <Plus className="w-3.5 h-3.5" /> Save resource
                  </button>
                }
              />
            ) : (
              <div>
                {recentResources.map((r) => (
                  <ItemRow
                    key={r.id}
                    actions={
                      <span className="text-[12px] text-[var(--text-muted)] capitalize">
                        {formatResourceMeta(r.sourcePlatform, r.contentType, r.status)}
                      </span>
                    }
                  >
                    <Link
                      to={`/knowledge/vault/${r.id}`}
                      className="flex items-center gap-2.5 min-w-0"
                    >
                      <PlatformIcon platform={r.sourcePlatform} />
                      <span className="text-[14px] text-[var(--text-primary)] hover:text-[var(--accent-primary)] truncate">
                        {r.title}
                      </span>
                    </Link>
                  </ItemRow>
                ))}
              </div>
            )}
          </ContentSection>
        );

      case 'upcoming_schedule': {
        const hasAny =
          upcomingEvents.length > 0 || dueRevisions.length > 0 || upcomingTasks.length > 0;
        return (
          <ContentSection
            key={id}
            title="Upcoming Schedule"
            action={
              <Link
                to="/execution/calendar"
                className="text-[12.5px] text-[var(--text-muted)] hover:text-[var(--text-primary)] transition-colors"
              >
                Calendar →
              </Link>
            }
          >
            {!hasAny ? (
              <MinimalEmptyState
                title="No scheduled events."
                action={
                  <button
                    type="button"
                    onClick={() => navigate('/execution/calendar')}
                    className="inline-flex items-center gap-1 text-[12.5px] font-medium text-[var(--accent-primary)] hover:underline cursor-pointer"
                  >
                    <Plus className="w-3.5 h-3.5" /> Create event
                  </button>
                }
              />
            ) : (
              <div>
                {upcomingEvents.map((ev) => (
                  <ItemRow
                    key={ev.id}
                    actions={
                      <span className="font-mono text-[12px] text-[var(--text-muted)]">
                        {formatDateKey(ev.date, df)} {ev.startTime ?? ''}
                      </span>
                    }
                  >
                    <div className="flex items-center gap-2.5 min-w-0">
                      <CalendarIcon className="w-3.5 h-3.5 text-[var(--accent-primary)] shrink-0" />
                      <span className="text-[14px] text-[var(--text-primary)] truncate">
                        {ev.title}
                      </span>
                    </div>
                  </ItemRow>
                ))}
                {dueRevisions.slice(0, 4).map((rev) => (
                  <ItemRow
                    key={rev.id}
                    actions={
                      <span className="font-mono text-[12px] text-[var(--status-warning)]">
                        {compareDateKeys(rev.date, todayKey) <= 0
                          ? 'Due'
                          : formatDateKey(rev.date, df)}
                      </span>
                    }
                  >
                    <Link
                      to="/learning/revision"
                      className="text-[14px] text-[var(--text-primary)] hover:text-[var(--accent-primary)] truncate block"
                    >
                      Revise: {rev.title}
                    </Link>
                  </ItemRow>
                ))}
                {upcomingTasks.slice(0, 4).map((t) => (
                  <ItemRow
                    key={t.id}
                    actions={
                      <span className="font-mono text-[12px] text-[var(--text-muted)]">
                        {formatDateKey(t.dueDate, df)}
                      </span>
                    }
                  >
                    <span className="text-[14px] text-[var(--text-secondary)] truncate block">
                      {t.title}
                    </span>
                  </ItemRow>
                ))}
              </div>
            )}
          </ContentSection>
        );
      }

      case 'progress_summary': {
        const doneCount = activeTasks.filter((t) => t.status === 'done').length;
        const taskCompletionPct =
          activeTasks.length === 0 ? 0 : Math.round((doneCount / activeTasks.length) * 100);
        return (
          <ContentSection
            key={id}
            title="Progress"
            action={
              <Link
                to="/insights/analytics"
                className="text-[12.5px] text-[var(--text-muted)] hover:text-[var(--text-primary)] transition-colors"
              >
                Analytics →
              </Link>
            }
          >
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-6 pt-1">
              <div className="space-y-1.5">
                <div className="flex items-baseline justify-between text-[13px]">
                  <span className="text-[var(--text-secondary)]">Tasks</span>
                  <span className="font-mono text-[12px] text-[var(--text-primary)] tabular-nums">
                    {doneCount} / {activeTasks.length} completed
                  </span>
                </div>
                <div className="h-[3px] w-full rounded-full bg-[var(--bg-elevated)] overflow-hidden">
                  <div
                    className="h-full bg-[var(--accent-primary)]"
                    style={{ width: `${taskCompletionPct}%` }}
                  />
                </div>
              </div>

              <div className="space-y-1.5">
                <div className="text-[13px] text-[var(--text-secondary)]">Active Projects</div>
                {activeProjects.length === 0 ? (
                  <p className="text-[12.5px] text-[var(--text-muted)]">No active projects</p>
                ) : (
                  activeProjects.slice(0, 2).map((p) => {
                    const prog = calculateProjectProgress(p, snapshot.tasks);
                    return (
                      <div key={p.id} className="space-y-1">
                        <div className="flex items-center justify-between text-[12.5px]">
                          <span className="truncate text-[var(--text-primary)]">{p.name}</span>
                          <span className="font-mono text-[var(--text-muted)]">
                            {prog.percentage}%
                          </span>
                        </div>
                        <div className="h-[3px] w-full rounded-full bg-[var(--bg-elevated)] overflow-hidden">
                          <div
                            className="h-full bg-[var(--status-success)]"
                            style={{ width: `${prog.percentage}%` }}
                          />
                        </div>
                      </div>
                    );
                  })
                )}
              </div>

              <div className="space-y-1.5">
                <div className="text-[13px] text-[var(--text-secondary)]">Learning Tracks</div>
                {activeTracks.length === 0 ? (
                  <p className="text-[12.5px] text-[var(--text-muted)]">
                    No learning tracks created
                  </p>
                ) : (
                  activeTracks.slice(0, 2).map((tr) => {
                    const tp = calculateTrackProgress(tr);
                    return (
                      <div key={tr.id} className="space-y-1">
                        <div className="flex items-center justify-between text-[12.5px]">
                          <span className="truncate text-[var(--text-primary)]">{tr.name}</span>
                          <span className="font-mono text-[var(--text-muted)]">
                            {tp.completionPct}% · L{tp.averageCompetency}
                          </span>
                        </div>
                        <div className="h-[3px] w-full rounded-full bg-[var(--bg-elevated)] overflow-hidden">
                          <div
                            className="h-full bg-[var(--accent-primary)]"
                            style={{ width: `${tp.completionPct}%` }}
                          />
                        </div>
                      </div>
                    );
                  })
                )}
              </div>
            </div>
          </ContentSection>
        );
      }

      default:
        return null;
    }
  };

  const inboxCount = snapshot.inbox.filter(
    (i) => !i.deletedAt && i.status === 'unprocessed',
  ).length;
  const vaultCount = snapshot.resources.filter((r) => !r.deletedAt).length;
  const notesCount = snapshot.notes.filter((n) => !n.deletedAt).length;
  const dueRevisionCount = dueRevisions.filter((r) => compareDateKeys(r.date, todayKey) <= 0).length;

  return (
    <div className="space-y-7 max-w-4xl">
      <PageHeader
        eyebrow={formatDateKey(todayKey, df)}
        title={
          <>
            {ambientEffects && <SiriusCelestialMark size={20} ambientRing />}
            <span>
              {prefs?.ownerName?.trim()
                ? `${getGreetingForTimezone(tz)}, ${prefs.ownerName.trim()}`
                : getGreetingForTimezone(tz)}
            </span>
          </>
        }
        actions={
          <>
            <Button
              variant="ghost"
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
          </>
        }
      />

      {/* Compact inline statistics strip */}
      <div className="flex flex-wrap items-center gap-x-5 gap-y-2 py-1 text-[12.5px]">
        <InlineMetric label="Inbox Queue" value={inboxCount} to="/inbox" />
        <span className="text-[var(--border-strong)]" aria-hidden="true">·</span>
        <InlineMetric label="Vault Resources" value={vaultCount} to="/knowledge/vault" />
        <span className="text-[var(--border-strong)]" aria-hidden="true">·</span>
        <InlineMetric label="Notes" value={notesCount} to="/knowledge/notes" />
        <span className="text-[var(--border-strong)]" aria-hidden="true">·</span>
        <InlineMetric label="Due Revisions" value={dueRevisionCount} to="/learning/revision" />
      </div>

      {/* Inline dashboard customization */}
      <AnimatePresence initial={false}>
        {customizing && (
          <motion.div
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: 'auto' }}
            exit={{ opacity: 0, height: 0 }}
            transition={{ duration: MOTION_DURATIONS.base, ease: MOTION_EASING.out }}
            className="overflow-hidden"
          >
            <div className="rounded-[8px] border border-[var(--border-primary)] bg-[var(--bg-surface)] p-4 space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-[var(--text-primary)]">
                  Arrange Home Sections
                </span>
                <Button
                  size="xs"
                  variant="ghost"
                  icon={<RotateCcw className="w-3 h-3" />}
                  onClick={() =>
                    updatePrefs.mutate({
                      dashboardWidgets: DEFAULT_DASHBOARD_WIDGETS.map((w) => ({ ...w })),
                    })
                  }
                >
                  Restore Default
                </Button>
              </div>
              <div className="divide-y divide-[var(--border-subtle)]">
                {widgets.map((w, idx) => (
                  <motion.div
                    key={w.id}
                    layout
                    transition={MOTION_SPRINGS.crisp}
                    className="flex items-center justify-between py-1.5 text-xs"
                  >
                    <span className="text-[var(--text-primary)]">{w.title}</span>
                    <div className="flex items-center gap-1">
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
                  </motion.div>
                ))}
              </div>
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Open vertical workspace sections */}
      <div className="space-y-8">
        {widgets
          .filter((w) => w.visible)
          .map((w, idx, visibleArr) => (
            <motion.div key={w.id} layout transition={MOTION_SPRINGS.soft} className="space-y-8">
              {renderSection(w.id)}
              {idx < visibleArr.length - 1 && <SectionDivider />}
            </motion.div>
          ))}
      </div>

      {widgets.every((w) => !w.visible) && (
        <MinimalEmptyState
          title="All home sections are hidden."
          action={
            <Button
              size="sm"
              variant="secondary"
              onClick={() =>
                updatePrefs.mutate({
                  dashboardWidgets: DEFAULT_DASHBOARD_WIDGETS.map((w) => ({ ...w })),
                })
              }
            >
              Restore Default Layout
            </Button>
          }
        />
      )}

      <TaskModal open={taskModalOpen} onOpenChange={setTaskModalOpen} />
    </div>
  );
}
