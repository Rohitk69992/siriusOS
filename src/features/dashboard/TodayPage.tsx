import { Link, useNavigate } from 'react-router-dom';
import { Calendar, Plus, Sun } from 'lucide-react';
import { PriorityBadge, TaskStatusBadge } from '@/components/shared/StatusBadge';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Checkbox } from '@/components/ui/Primitives';
import { SpatialSurface } from '@/components/ui/SpatialSurface';
import {
  ContentSection,
  InlineMetric,
  ItemRow,
  MinimalEmptyState,
  PageHeader,
} from '@/components/ui/WorkspacePrimitives';
import {
  useWorkspaceMutation,
  useWorkspacePreferences,
  useWorkspaceSnapshot,
} from '@/hooks/useWorkspaceData';
import { workspaceService } from '@/services/workspace';
import { compareDateKeys, formatDateKey, getTodayDateKey, isOverdueDateKey } from '@/utils/dates';

export function TodayPage() {
  const navigate = useNavigate();
  const { data: snapshot } = useWorkspaceSnapshot();
  const { data: prefs } = useWorkspacePreferences();
  const updateTask = useWorkspaceMutation(
    ({ id, patch }: { id: string; patch: Parameters<typeof workspaceService.updateTask>[1] }) =>
      workspaceService.updateTask(id, patch),
  );

  if (!snapshot) return null;

  const tz = prefs?.timezone ?? 'Asia/Kolkata';
  const df = prefs?.dateFormat ?? 'DD MMM YYYY';
  const todayKey = getTodayDateKey(tz);

  const todayTasks = snapshot.tasks.filter(
    (t) =>
      !t.deletedAt &&
      !t.archivedAt &&
      (t.dueDate === todayKey ||
        t.scheduledDate === todayKey ||
        t.pinnedToday ||
        (t.status !== 'done' && isOverdueDateKey(t.dueDate, todayKey))),
  );

  const todayEvents = snapshot.calendarEvents.filter(
    (e) => !e.deletedAt && e.date === todayKey,
  );

  const dueRevisions = snapshot.learningTracks.flatMap((tr) =>
    tr.modules.flatMap((m) =>
      m.topics
        .filter((topic) => topic.nextRevisionDate && compareDateKeys(topic.nextRevisionDate, todayKey) <= 0)
        .map((topic) => ({ trackId: tr.id, trackName: tr.name, topic })),
    ),
  );

  const immediateTasks = todayTasks.filter((t) => t.status !== 'done');
  const completedTodayTasks = todayTasks.filter((t) => t.status === 'done');
  const deferredTasks = snapshot.tasks
    .filter(
      (t) =>
        !t.deletedAt &&
        !t.archivedAt &&
        t.status !== 'done' &&
        !todayTasks.some((dt) => dt.id === t.id) &&
        ((t.dueDate && compareDateKeys(t.dueDate, todayKey) > 0) ||
          (t.scheduledDate && compareDateKeys(t.scheduledDate, todayKey) > 0)),
    )
    .slice(0, 6);

  return (
    <div className="space-y-6 w-full">
      <PageHeader
        eyebrow={formatDateKey(todayKey, df)}
        title={
          <span className="inline-flex items-center gap-2.5">
            <Sun className="w-5 h-5 text-[var(--accent-starlight)]" />
            <span>Today</span>
          </span>
        }
        subtitle="Immediate priorities, scheduled sessions, due revisions, and upcoming work."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <InlineMetric label="Immediate" value={immediateTasks.length} />
            <InlineMetric label="Completed" value={completedTodayTasks.length} />
            <InlineMetric label="Due Revisions" value={dueRevisions.length} to="/learning/revision" />
          </div>
        }
      />

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        <div className="lg:col-span-7 space-y-5">
          <SpatialSurface level="workspace" spotlight className="p-5">
            <ContentSection
              title="Immediate Work"
              count={immediateTasks.length}
              action={
                <Link
                  to="/execution/tasks"
                  className="text-[12.5px] text-[var(--text-muted)] hover:text-[var(--text-primary)]"
                >
                  All tasks →
                </Link>
              }
            >
              {immediateTasks.length === 0 ? (
                <MinimalEmptyState
                  title="No immediate tasks remaining for today."
                  action={
                    <Button
                      size="xs"
                      variant="secondary"
                      icon={<Plus className="w-3.5 h-3.5" />}
                      onClick={() => navigate('/execution/tasks?new=1')}
                    >
                      Create task
                    </Button>
                  }
                />
              ) : (
                <div>
                  {immediateTasks.map((t) => (
                    <ItemRow
                      key={t.id}
                      actions={
                        <div className="flex items-center gap-1.5">
                          {isOverdueDateKey(t.dueDate, todayKey) && (
                            <Badge variant="error">Overdue</Badge>
                          )}
                          <TaskStatusBadge status={t.status} />
                          <PriorityBadge priority={t.priority} />
                        </div>
                      }
                    >
                      <Checkbox
                        checked={false}
                        onCheckedChange={() =>
                          updateTask.mutate({ id: t.id, patch: { status: 'done' } })
                        }
                        label={t.title}
                      />
                    </ItemRow>
                  ))}
                </div>
              )}
            </ContentSection>
          </SpatialSurface>

          {completedTodayTasks.length > 0 && (
            <SpatialSurface level="panel" className="p-5">
              <ContentSection title="Completed Today" count={completedTodayTasks.length}>
                <div>
                  {completedTodayTasks.map((t) => (
                    <ItemRow
                      key={t.id}
                      actions={<TaskStatusBadge status={t.status} />}
                    >
                      <Checkbox
                        checked
                        onCheckedChange={() =>
                          updateTask.mutate({ id: t.id, patch: { status: 'todo' } })
                        }
                        label={t.title}
                      />
                    </ItemRow>
                  ))}
                </div>
              </ContentSection>
            </SpatialSurface>
          )}

          {deferredTasks.length > 0 && (
            <SpatialSurface level="panel" className="p-5">
              <ContentSection title="Scheduled & Deferred" count={deferredTasks.length}>
                <div>
                  {deferredTasks.map((t) => (
                    <ItemRow
                      key={t.id}
                      actions={
                        <span className="font-mono text-[11px] text-[var(--text-muted)]">
                          {t.scheduledDate || t.dueDate
                            ? formatDateKey((t.scheduledDate || t.dueDate)!, df)
                            : 'Scheduled'}
                        </span>
                      }
                    >
                      <span className="text-[13.5px] text-[var(--text-secondary)] truncate block">
                        {t.title}
                      </span>
                    </ItemRow>
                  ))}
                </div>
              </ContentSection>
            </SpatialSurface>
          )}
        </div>

        <div className="lg:col-span-5 space-y-5">
          <SpatialSurface level="panel" spotlight className="p-5">
            <ContentSection title="Today's Events" count={todayEvents.length}>
              {todayEvents.length === 0 ? (
                <MinimalEmptyState
                  title="No scheduled events."
                  action={
                    <button
                      type="button"
                      onClick={() => navigate('/execution/calendar')}
                      className="text-[12.5px] font-medium text-[var(--accent-starlight)] hover:underline cursor-pointer"
                    >
                      + Create event
                    </button>
                  }
                />
              ) : (
                <div>
                  {todayEvents.map((ev) => (
                    <ItemRow
                      key={ev.id}
                      actions={
                        <span className="font-mono text-[12px] text-[var(--text-muted)]">
                          {ev.allDay ? 'All day' : `${ev.startTime ?? ''} – ${ev.endTime ?? ''}`}
                        </span>
                      }
                    >
                      <div className="flex items-center gap-2 text-[14px]">
                        <Calendar className="w-3.5 h-3.5 text-[var(--accent-starlight)] shrink-0" />
                        <span className="text-[var(--text-primary)]">{ev.title}</span>
                      </div>
                    </ItemRow>
                  ))}
                </div>
              )}
            </ContentSection>
          </SpatialSurface>

          <SpatialSurface level="panel" spotlight className="p-5">
            <ContentSection title="Due Revisions" count={dueRevisions.length}>
              {dueRevisions.length === 0 ? (
                <MinimalEmptyState title="No topics due for revision today." />
              ) : (
                <div>
                  {dueRevisions.map(({ trackId, trackName, topic }) => (
                    <ItemRow
                      key={topic.id}
                      actions={
                        <span className="text-[12px] text-[var(--text-muted)]">{trackName}</span>
                      }
                    >
                      <Link
                        to={`/learning/revision?topic=${topic.id}&track=${trackId}`}
                        className="text-[14px] font-medium text-[var(--text-primary)] hover:text-[var(--accent-starlight)]"
                      >
                        {topic.title}
                      </Link>
                    </ItemRow>
                  ))}
                </div>
              )}
            </ContentSection>
          </SpatialSurface>
        </div>
      </div>
    </div>
  );
}
