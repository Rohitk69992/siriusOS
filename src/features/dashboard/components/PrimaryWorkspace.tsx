import { useState, type ReactNode } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { motion } from 'motion/react';
import {
  Activity,
  ArrowUpRight,
  BookOpen,
  FileText,
  FolderKanban,
  Github,
  Globe,
  GraduationCap,
  Linkedin,
  PanelRightClose,
  PanelRightOpen,
  Pin,
  Plus,
  SlidersHorizontal,
  Youtube,
} from 'lucide-react';
import { ParticleMorphCanvas } from '@/components/spatial/ParticleMorphCanvas';
import type { ParticleFormation } from '@/components/spatial/formations';
import { SpatialSurface } from '@/components/ui/SpatialSurface';
import { SiriusCelestialMark } from '@/components/shared/SiriusCelestialMark';
import { PriorityBadge } from '@/components/shared/StatusBadge';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Checkbox } from '@/components/ui/Primitives';
import {
  ContentSection,
  ContextualActions,
  ItemRow,
  MinimalEmptyState,
} from '@/components/ui/WorkspacePrimitives';
import { useEffectiveMotion } from '@/hooks/useEffectiveMotion';
import { useUpdatePreferences, useWorkspaceMutation } from '@/hooks/useWorkspaceData';
import { workspaceService } from '@/services/workspace';
import { DEFAULT_DASHBOARD_WIDGETS } from '@/storage/migrations';
import { useFocusStore } from '@/stores/useFocusStore';
import { useUIStore } from '@/stores/useUIStore';
import { MOTION_SPRINGS } from '@/styles/motion';
import type { EntityType, SourcePlatform, WorkspaceSnapshot } from '@/types/domain';
import type { DashboardWidgetConfig, WorkspacePreferences } from '@/types/settings';
import {
  addDaysToDateKey,
  compareDateKeys,
  formatDateKey,
  formatTimestamp,
  getGreetingForTimezone,
  isOverdueDateKey,
} from '@/utils/dates';
import { calculateProjectProgress, calculateTrackProgress } from '@/utils/progress';
import { InlineMetrics } from './InlineMetrics';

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

interface ContinueEntry {
  key: string;
  label: string;
  route: string;
  typeLabel: string;
  trailingLabel?: string;
  sortTime: string;
  icon: ReactNode;
}

export interface PrimaryWorkspaceProps {
  snapshot: WorkspaceSnapshot;
  prefs?: WorkspacePreferences;
  todayKey: string;
  widgets: DashboardWidgetConfig[];
  customizing: boolean;
  setCustomizing: (updater: (v: boolean) => boolean) => void;
  railCollapsed: boolean;
  onToggleRail: () => void;
  customizationSlot?: ReactNode;
}

export function PrimaryWorkspace({
  snapshot,
  prefs,
  todayKey,
  widgets,
  customizing,
  setCustomizing,
  railCollapsed,
  onToggleRail,
  customizationSlot,
}: PrimaryWorkspaceProps) {
  const navigate = useNavigate();
  const updatePrefs = useUpdatePreferences();
  const inspectItem = useUIStore((s) => s.inspectItem);
  const pushToast = useUIStore((s) => s.pushToast);
  const { ambientEffects, visualMode } = useEffectiveMotion();
  const focusActive = useFocusStore((s) => s.active);
  const [heroFormation, setHeroFormation] = useState<ParticleFormation>('celestial_core');

  const [quickTaskTitle, setQuickTaskTitle] = useState('');
  const [headerGlow, setHeaderGlow] = useState({ x: 32, y: 40, active: false });

  const createTask = useWorkspaceMutation((payload: Parameters<typeof workspaceService.createTask>[0]) =>
    workspaceService.createTask(payload),
  );
  const updateTask = useWorkspaceMutation(
    ({ id, patch }: { id: string; patch: Parameters<typeof workspaceService.updateTask>[1] }) =>
      workspaceService.updateTask(id, patch),
  );
  const updateResource = useWorkspaceMutation(
    ({ id, patch }: { id: string; patch: Parameters<typeof workspaceService.updateResource>[1] }) =>
      workspaceService.updateResource(id, patch),
  );

  const tz = prefs?.timezone ?? 'Asia/Kolkata';
  const df = prefs?.dateFormat ?? 'DD MMM YYYY';
  const nextWeekKey = addDaysToDateKey(todayKey, 7);

  const activeTasks = snapshot.tasks.filter((t) => !t.deletedAt && !t.archivedAt);
  const openTasks = activeTasks.filter((t) => t.status !== 'done');
  const pinnedPriorities = openTasks.filter((t) => t.pinnedToday).slice(0, 4);
  const overdueTasks = openTasks.filter((t) => isOverdueDateKey(t.dueDate, todayKey));
  const todayTasks = openTasks.filter(
    (t) => !t.pinnedToday && (t.dueDate === todayKey || t.scheduledDate === todayKey),
  );

  const activeResources = snapshot.resources.filter((r) => !r.deletedAt && !r.archivedAt);
  const recentResources = [...activeResources]
    .sort((a, b) => b.updatedAt.localeCompare(a.updatedAt))
    .slice(0, 6);

  const activeNotes = snapshot.notes.filter((n) => !n.deletedAt && !n.archivedAt);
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

  const inboxCount = (snapshot as {overviewInboxCount?:number}).overviewInboxCount ?? snapshot.inbox.filter(
    (i) => !i.deletedAt && i.status === 'unprocessed',
  ).length;
  const overview = snapshot as WorkspaceSnapshot & {
    overviewResourceCount?: number;
    overviewNoteCount?: number;
    overviewDueCount?: number;
    recentTopics?: {id:string; title:string; trackId:string; competencyLevel:number; stamp:string}[];
  };
  const vaultCount = overview.overviewResourceCount ?? snapshot.resources.filter(r => !r.deletedAt).length;
  const notesCount = overview.overviewNoteCount ?? snapshot.notes.filter((n) => !n.deletedAt).length;
  const dueRevisionCount = overview.overviewDueCount ?? dueRevisions.filter((r) => compareDateKeys(r.date, todayKey) <= 0).length;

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

  const pinEntityRef = (type: EntityType, id: string, title: string) => {
    const existing = prefs?.pinnedItemRefs ?? [];
    if (existing.some((ref) => ref.type === type && ref.id === id)) {
      pushToast({ title: `"${title}" is already pinned`, variant: 'info' });
      return;
    }
    updatePrefs.mutate({ pinnedItemRefs: [...existing, { type, id }] });
    pushToast({ title: `Pinned "${title}"`, variant: 'success' });
  };

  // Build unified "Continue Where You Left Off" across notes, PDFs, learning topics, projects, resources
  const continueEntries: ContinueEntry[] = [];
  for (const n of activeNotes) {
    continueEntries.push({
      key: `note-${n.id}`,
      label: n.title || 'Untitled note',
      route: `/knowledge/notes/${n.id}`,
      typeLabel: 'Note',
      sortTime: n.lastOpenedAt ?? n.updatedAt,
      icon: <FileText className="w-4 h-4 text-[var(--accent-primary)] shrink-0" />,
    });
  }
  for (const att of snapshot.attachments.filter((a) => !a.deletedAt && a.fileKind === 'pdf')) {
    continueEntries.push({
      key: `pdf-${att.id}`,
      label: att.name,
      route: `/knowledge/library?item=${att.id}`,
      typeLabel: 'PDF',
      trailingLabel: `p.${att.lastReadPage ?? 1}`,
      sortTime: att.lastOpenedAt ?? att.updatedAt,
      icon: <BookOpen className="w-4 h-4 text-[var(--status-info)] shrink-0" />,
    });
  }
  for (const topic of overview.recentTopics ?? []) {
    const track = activeTracks.find(t => t.id === topic.trackId);
    if (track) continueEntries.push({
      key: 'topic-' + topic.id, label: topic.title,
      route: '/learning?track=' + track.id + '&topic=' + topic.id,
      typeLabel: track.name, trailingLabel: 'L' + topic.competencyLevel,
      sortTime: topic.stamp,
      icon: <GraduationCap className="w-4 h-4 text-[var(--accent-primary)] shrink-0" />,
    });
  }
  for (const tr of activeTracks) {
    for (const m of tr.modules) {
      for (const tp of m.topics) {
        if (!tp.completed || tp.lastRevisedAt) {
          continueEntries.push({
            key: `topic-${tp.id}`,
            label: tp.title,
            route: `/learning?track=${tr.id}`,
            typeLabel: tr.name,
            trailingLabel: `L${tp.competencyLevel}`,
            sortTime: tp.lastRevisedAt ?? tr.updatedAt,
            icon: <GraduationCap className="w-4 h-4 text-[var(--accent-primary)] shrink-0" />,
          });
        }
      }
    }
  }
  for (const proj of activeProjects) {
    const prog = calculateProjectProgress(proj, snapshot.tasks);
    continueEntries.push({
      key: `proj-${proj.id}`,
      label: proj.name,
      route: `/execution/projects/${proj.id}`,
      typeLabel: 'Project',
      trailingLabel: `${prog.percentage}%`,
      sortTime: proj.updatedAt,
      icon: <FolderKanban className="w-4 h-4 text-[var(--status-success)] shrink-0" />,
    });
  }
  for (const res of activeResources.filter(
    (r) => r.status === 'in_progress' || Boolean(r.lastOpenedAt),
  )) {
    continueEntries.push({
      key: `res-${res.id}`,
      label: res.title,
      route: `/knowledge/vault/${res.id}`,
      typeLabel: res.sourcePlatform,
      trailingLabel: res.status.replace('_', ' '),
      sortTime: res.lastOpenedAt ?? res.updatedAt,
      icon: <PlatformIcon platform={res.sourcePlatform} />,
    });
  }
  const sortedContinueEntries = continueEntries
    .sort((a, b) => b.sortTime.localeCompare(a.sortTime))
    .slice(0, 6);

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
              <div className="py-1 space-y-2">
                <p className="text-[13px] text-[var(--text-muted)]">No tasks for today.</p>
                <form
                  onSubmit={handleQuickAddTask}
                  className="flex items-center gap-2 border-b border-[var(--border-subtle)] focus-within:border-[var(--border-primary)] transition-colors"
                >
                  <Plus className="w-3.5 h-3.5 text-[var(--accent-primary)] shrink-0" />
                  <input
                    type="text"
                    value={quickTaskTitle}
                    onChange={(e) => setQuickTaskTitle(e.target.value)}
                    placeholder="Add a task for today…"
                    aria-label="Quick add task for today"
                    className="h-8 flex-1 bg-transparent text-[13.5px] text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:outline-none"
                  />
                  {quickTaskTitle.trim() && (
                    <Button type="submit" size="xs" variant="ghost" disabled={createTask.isPending}>
                      Add
                    </Button>
                  )}
                </form>
              </div>
            ) : (
              <>
                <div>
                  {displayTasks.map((task) => {
                    const isOverdue = isOverdueDateKey(task.dueDate, todayKey);
                    return (
                      <ItemRow
                        key={task.id}
                        actions={
                          <ContextualActions
                            primary={
                              <div className="flex items-center gap-2">
                                {isOverdue ? (
                                  <span className="text-[11px] font-mono text-[var(--status-error)]">
                                    Overdue {formatDateKey(task.dueDate, df)}
                                  </span>
                                ) : task.dueDate ? (
                                  <span className="text-[11px] font-mono text-[var(--text-muted)]">
                                    {formatDateKey(task.dueDate, df)}
                                  </span>
                                ) : null}
                                {task.pinnedToday && (
                                  <Pin
                                    className="w-3 h-3 text-[var(--accent-primary)]"
                                    aria-label="Pinned priority"
                                  />
                                )}
                                {task.priority !== 'none' && (
                                  <PriorityBadge priority={task.priority} />
                                )}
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
                              {
                                label: 'Open in Tasks',
                                onSelect: () => navigate('/execution/tasks'),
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
                            title={task.title}
                            className="text-left text-[14px] text-[var(--text-primary)] hover:text-[var(--accent-primary)] truncate cursor-pointer"
                          >
                            {task.title}
                          </button>
                        </div>
                      </ItemRow>
                    );
                  })}
                </div>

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
                    <Button type="submit" size="xs" variant="ghost" disabled={createTask.isPending}>
                      Add
                    </Button>
                  )}
                </form>
              </>
            )}
          </ContentSection>
        );
      }

      case 'continue_reading':
        return (
          <ContentSection
            key={id}
            title="Continue Where You Left Off"
            count={sortedContinueEntries.length > 0 ? sortedContinueEntries.length : undefined}
            action={
              <Link
                to="/knowledge/notes"
                className="text-[12.5px] text-[var(--text-muted)] hover:text-[var(--text-primary)] transition-colors"
              >
                Notes →
              </Link>
            }
          >
            {sortedContinueEntries.length === 0 ? (
              <MinimalEmptyState
                title="No recent notes, documents, learning topics, or projects."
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
                {sortedContinueEntries.map((item) => (
                  <ItemRow key={item.key}>
                    <Link
                      to={item.route}
                      title={item.label}
                      className="flex items-center justify-between gap-3 min-w-0"
                    >
                      <span className="flex items-center gap-2.5 min-w-0 flex-1">
                        {item.icon}
                        <span className="text-[14px] text-[var(--text-primary)] truncate">
                          {item.label}
                        </span>
                      </span>
                      <span className="flex items-center gap-2 text-[12px] text-[var(--text-muted)] shrink-0">
                        <span className="truncate max-w-[110px]">{item.typeLabel}</span>
                        {item.trailingLabel && (
                          <span className="font-mono text-[11px]">{item.trailingLabel}</span>
                        )}
                        <ArrowUpRight className="w-3.5 h-3.5 opacity-60" />
                      </span>
                    </Link>
                  </ItemRow>
                ))}
              </div>
            )}
          </ContentSection>
        );

      case 'recent_captures':
        return (
          <ContentSection
            key={id}
            title="Recently Captured Resources"
            count={recentResources.length}
            action={
              <Link
                to="/knowledge/vault"
                className="text-[12.5px] whitespace-nowrap shrink-0 text-[var(--text-muted)] hover:text-[var(--text-primary)] transition-colors"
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
                      <ContextualActions
                        primary={
                          <span className="text-[12px] text-[var(--text-muted)] capitalize">
                            {formatResourceMeta(r.sourcePlatform, r.contentType, r.status)}
                          </span>
                        }
                        overflow={[
                          {
                            label: 'Inspect details',
                            onSelect: () => inspectItem({ type: 'resource', id: r.id }),
                          },
                          {
                            label: r.status === 'completed' ? 'Mark as Unread' : 'Mark as Completed',
                            onSelect: () =>
                              updateResource.mutate({
                                id: r.id,
                                patch: { status: r.status === 'completed' ? 'unread' : 'completed' },
                              }),
                          },
                          {
                            label: 'Pin to Utility Rail',
                            onSelect: () => pinEntityRef('resource', r.id, r.title),
                          },
                          {
                            label: 'Open original URL',
                            onSelect: () => window.open(r.url, '_blank', 'noopener,noreferrer'),
                          },
                        ]}
                      />
                    }
                  >
                    <Link
                      to={`/knowledge/vault/${r.id}`}
                      title={r.title}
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

      case 'progress_summary': {
        const doneCount = activeTasks.filter((t) => t.status === 'done').length;
        const taskCompletionPct =
          activeTasks.length === 0 ? 0 : Math.round((doneCount / activeTasks.length) * 100);
        const recentActivities = snapshot.activities.slice(0, 5);
        const hasSecondaryProgress = activeProjects.length > 0 || activeTracks.length > 0;

        return (
          <ContentSection
            key={id}
            title="Progress & Activity"
            action={
              <div className="flex items-center gap-3 text-[12.5px]">
                {recentActivities.length > 0 && (
                  <Link
                    to="/activity"
                    className="text-[var(--text-muted)] hover:text-[var(--text-primary)] transition-colors"
                  >
                    Activity →
                  </Link>
                )}
                <Link
                  to="/insights/analytics"
                  className="text-[var(--text-muted)] hover:text-[var(--text-primary)] transition-colors"
                >
                  Analytics →
                </Link>
              </div>
            }
          >
            <div className="space-y-5">
              <div
                className={`grid gap-6 pt-1 ${
                  hasSecondaryProgress
                    ? 'grid-cols-1 md:grid-cols-2 xl:grid-cols-3'
                    : 'grid-cols-1 max-w-md'
                }`}
              >
                <div className="space-y-1.5">
                  <div className="flex items-baseline justify-between text-[13px]">
                    <span className="text-[var(--text-secondary)]">Tasks</span>
                    <span className="font-mono text-[12px] text-[var(--text-primary)] tabular-nums">
                      {doneCount} / {activeTasks.length} completed
                    </span>
                  </div>
                  <div className="h-[3px] w-full rounded-full bg-[var(--bg-elevated)] overflow-hidden">
                    <div
                      className="h-full bg-[var(--accent-primary)] transition-[width] duration-300"
                      style={{ width: `${taskCompletionPct}%` }}
                    />
                  </div>
                </div>

                {activeProjects.length > 0 && (
                  <div className="space-y-1.5">
                    <div className="text-[13px] text-[var(--text-secondary)]">Active Projects</div>
                    {activeProjects.slice(0, 2).map((p) => {
                      const prog = calculateProjectProgress(p, snapshot.tasks);
                      return (
                        <Link
                          key={p.id}
                          to={`/execution/projects/${p.id}`}
                          className="block space-y-1 group"
                        >
                          <div className="flex items-center justify-between text-[12.5px]">
                            <span className="truncate text-[var(--text-primary)] group-hover:text-[var(--accent-primary)]">
                              {p.name}
                            </span>
                            <span className="font-mono text-[var(--text-muted)]">
                              {prog.percentage}%
                            </span>
                          </div>
                          <div className="h-[3px] w-full rounded-full bg-[var(--bg-elevated)] overflow-hidden">
                            <div
                              className="h-full bg-[var(--status-success)] transition-[width] duration-300"
                              style={{ width: `${prog.percentage}%` }}
                            />
                          </div>
                        </Link>
                      );
                    })}
                  </div>
                )}

                {activeTracks.length > 0 && (
                  <div className="space-y-1.5">
                    <div className="text-[13px] text-[var(--text-secondary)]">Learning Tracks</div>
                    {activeTracks.slice(0, 2).map((tr) => {
                      const tp = overview.overviewNoteCount != null ? tr as typeof tr & ReturnType<typeof calculateTrackProgress> : calculateTrackProgress(tr);
                      return (
                        <Link key={tr.id} to="/learning" className="block space-y-1 group">
                          <div className="flex items-center justify-between text-[12.5px]">
                            <span className="truncate text-[var(--text-primary)] group-hover:text-[var(--accent-primary)]">
                              {tr.name}
                            </span>
                            <span className="font-mono text-[var(--text-muted)]">
                              {tp.completionPct}% · L{tp.averageCompetency}
                            </span>
                          </div>
                          <div className="h-[3px] w-full rounded-full bg-[var(--bg-elevated)] overflow-hidden">
                            <div
                              className="h-full bg-[var(--accent-primary)] transition-[width] duration-300"
                              style={{ width: `${tp.completionPct}%` }}
                            />
                          </div>
                        </Link>
                      );
                    })}
                  </div>
                )}
              </div>

              {recentActivities.length > 0 && (
                <div className="border-t border-[var(--border-subtle)] pt-3 space-y-0.5">
                  {recentActivities.map((entry) => (
                    <div
                      key={entry.id}
                      className="flex items-center justify-between gap-3 py-1 text-[12.5px]"
                    >
                      <div className="flex items-center gap-2 min-w-0">
                        <Activity className="w-3 h-3 text-[var(--text-muted)] shrink-0" />
                        <Badge variant="neutral">{entry.entityType.replace('_', ' ')}</Badge>
                        <span className="text-[var(--text-secondary)] shrink-0">{entry.action}</span>
                        <span className="text-[var(--text-primary)] truncate" title={entry.entityTitle}>
                          {entry.entityTitle}
                        </span>
                      </div>
                      <span className="font-mono text-[11px] text-[var(--text-muted)] shrink-0">
                        {formatTimestamp(entry.timestamp, tz, df)}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </ContentSection>
        );
      }

      default:
        return null;
    }
  };

  const activeFormation: ParticleFormation = focusActive ? 'focus_ring' : heroFormation;

  return (
    <div className="space-y-6 min-w-0 flex-1">
      {/* Celestial Personal Command Centre Hero Surface */}
      <SpatialSurface
        level="panel"
        spotlight
        onMouseMove={(e) => {
          if (!ambientEffects) return;
          const rect = e.currentTarget.getBoundingClientRect();
          if (rect.width <= 0 || rect.height <= 0) return;
          const x = Math.round(((e.clientX - rect.left) / rect.width) * 100);
          const y = Math.round(((e.clientY - rect.top) / rect.height) * 100);
          setHeaderGlow({ x, y, active: true });
        }}
        onMouseLeave={() => setHeaderGlow((prev) => ({ ...prev, active: false }))}
        className="relative rounded-[var(--radius-lg)] p-5 sm:p-6 overflow-hidden"
      >
        {ambientEffects && visualMode !== 'focus' && (
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-0 transition-opacity duration-300"
            style={{
              opacity: headerGlow.active ? 1 : 0.55,
              background: `radial-gradient(480px circle at ${headerGlow.x}% ${headerGlow.y}%, rgba(99, 102, 241, 0.11), rgba(103, 232, 249, 0.04) 48%, transparent 72%)`,
            }}
          />
        )}

        <div className="relative z-10 flex flex-col lg:flex-row lg:items-center justify-between gap-5">
          <div className="space-y-4 min-w-0 flex-1">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="space-y-1 min-w-0">
                <div className="inline-flex items-center gap-2 text-[11px] font-mono uppercase tracking-[0.1em] text-[var(--accent-starlight)]">
                  <span>{formatDateKey(todayKey, df)}</span>
                  <span className="text-[var(--border-strong)]">·</span>
                  <span>{focusActive ? 'Focus Active' : 'Command Centre'}</span>
                </div>
                <h1 className="flex items-center gap-2.5 text-[24px] sm:text-[26px] font-semibold tracking-[-0.025em] text-[var(--text-primary)] leading-tight">
                  <SiriusCelestialMark size={22} ambientRing />
                  <span className="truncate">
                    {prefs?.ownerName?.trim()
                      ? `${getGreetingForTimezone(tz)}, ${prefs.ownerName.trim()}`
                      : getGreetingForTimezone(tz)}
                  </span>
                </h1>
              </div>

              <div className="flex items-center gap-1.5 shrink-0">
                <Button
                  variant="secondary"
                  size="sm"
                  icon={
                    railCollapsed ? (
                      <PanelRightOpen className="w-3.5 h-3.5" />
                    ) : (
                      <PanelRightClose className="w-3.5 h-3.5" />
                    )
                  }
                  onClick={onToggleRail}
                  aria-label={railCollapsed ? 'Show utility rail' : 'Hide utility rail'}
                >
                  <span className="hidden sm:inline">
                    {railCollapsed ? 'Show Rail' : 'Hide Rail'}
                  </span>
                </Button>
                <Button
                  variant={customizing ? 'primary' : 'secondary'}
                  size="sm"
                  icon={<SlidersHorizontal className="w-3.5 h-3.5" />}
                  onClick={() => setCustomizing((v) => !v)}
                >
                  {customizing ? 'Done' : 'Customize'}
                </Button>
              </div>
            </div>

            {/* Inline clickable workspace metrics */}
            <InlineMetrics
              inboxCount={inboxCount}
              vaultCount={vaultCount}
              notesCount={notesCount}
              pendingTasksCount={openTasks.length}
              dueRevisionCount={dueRevisionCount}
            />
          </div>

          {/* Signature Spatial Particle Morph Core Viewport */}
          <div className="hidden sm:flex flex-col items-center gap-2 shrink-0">
            <div className="relative h-[126px] w-[196px] rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--bg-app)]/75 overflow-hidden">
              <ParticleMorphCanvas
                formation={activeFormation}
                particleCount={240}
                interactive
                driftSpeed={focusActive ? 0.55 : 0.9}
                opacity={0.92}
                pointSize={5.4}
                radiusScale={1.08}
                className="w-full h-full"
              />
            </div>
            <div
              role="group"
              aria-label="Core particle formation"
              className="inline-flex items-center gap-1 rounded-full border border-[var(--border-subtle)] bg-[var(--bg-app)]/80 p-0.5 text-[10px]"
            >
              {(
                [
                  ['celestial_core', 'Core'],
                  ['orbital_system', 'Orbits'],
                  ['knowledge_nebula', 'Nebula'],
                  ['data_wave', 'Wave'],
                ] as const
              ).map(([fId, label]) => (
                <button
                  key={fId}
                  type="button"
                  onClick={() => setHeroFormation(fId)}
                  className={`rounded-full px-2 py-0.5 transition-colors cursor-pointer ${
                    activeFormation === fId
                      ? 'bg-[var(--accent-soft)] text-[var(--accent-starlight)] font-medium'
                      : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>
        </div>
      </SpatialSurface>

      {/* Inline dashboard & rail customization drawer */}
      {customizationSlot}

      {/* Asymmetric modular workspace grid */}
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-5 items-start">
        {widgets
          .filter((w) => w.visible && w.id !== 'upcoming_schedule')
          .map((w) => {
            const isWide = w.id === 'priorities' || w.id === 'progress_summary';
            return (
              <motion.div
                key={w.id}
                layout
                transition={MOTION_SPRINGS.soft}
                className={isWide ? 'xl:col-span-2' : 'xl:col-span-1'}
              >
                <SpatialSurface level="workspace" spotlight className="p-5 h-full">
                  {renderSection(w.id)}
                </SpatialSurface>
              </motion.div>
            );
          })}
      </div>

      {widgets.filter((w) => w.visible && w.id !== 'upcoming_schedule').length === 0 && (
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
    </div>
  );
}
