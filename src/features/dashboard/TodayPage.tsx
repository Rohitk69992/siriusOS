import { Link, useNavigate } from 'react-router-dom';
import { Calendar, Plus, Sun } from 'lucide-react';
import { PriorityBadge, TaskStatusBadge } from '@/components/shared/StatusBadge';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Checkbox } from '@/components/ui/Primitives';
import {
  ContentSection,
  ItemRow,
  MinimalEmptyState,
  PageHeader,
  SectionDivider,
} from '@/components/ui/WorkspacePrimitives';
import {
  useWorkspaceMutation,
  useWorkspacePreferences,
  useWorkspaceSnapshot,
} from '@/hooks/useWorkspaceData';
import { workspaceService } from '@/services/mock/mockWorkspaceService';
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

  return (
    <div className="space-y-8 max-w-4xl">
      <PageHeader
        eyebrow={formatDateKey(todayKey, df)}
        title={
          <>
            <Sun className="w-5 h-5 text-[var(--accent-primary)]" />
            Today
          </>
        }
        subtitle="Daily tasks, scheduled events, and due spaced-repetition topics."
      />

      <ContentSection
        title="Actionable Tasks"
        count={todayTasks.length}
        action={
          <Link
            to="/execution/tasks"
            className="text-[12.5px] text-[var(--text-muted)] hover:text-[var(--text-primary)]"
          >
            All tasks →
          </Link>
        }
      >
        {todayTasks.length === 0 ? (
          <MinimalEmptyState
            title="No tasks for today."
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
            {todayTasks.map((t) => (
              <ItemRow
                key={t.id}
                actions={
                  <div className="flex items-center gap-1.5">
                    {isOverdueDateKey(t.dueDate, todayKey) && t.status !== 'done' && (
                      <Badge variant="error">Overdue</Badge>
                    )}
                    <TaskStatusBadge status={t.status} />
                    <PriorityBadge priority={t.priority} />
                  </div>
                }
              >
                <Checkbox
                  checked={t.status === 'done'}
                  onCheckedChange={(checked) =>
                    updateTask.mutate({ id: t.id, patch: { status: checked ? 'done' : 'todo' } })
                  }
                  label={t.title}
                />
              </ItemRow>
            ))}
          </div>
        )}
      </ContentSection>

      <SectionDivider />

      <div className="grid grid-cols-1 md:grid-cols-2 gap-8">
        <ContentSection title="Today's Events" count={todayEvents.length}>
          {todayEvents.length === 0 ? (
            <MinimalEmptyState
              title="No scheduled events."
              action={
                <button
                  type="button"
                  onClick={() => navigate('/execution/calendar')}
                  className="text-[12.5px] font-medium text-[var(--accent-primary)] hover:underline cursor-pointer"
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
                    <Calendar className="w-3.5 h-3.5 text-[var(--accent-primary)] shrink-0" />
                    <span className="text-[var(--text-primary)]">{ev.title}</span>
                  </div>
                </ItemRow>
              ))}
            </div>
          )}
        </ContentSection>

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
                    className="text-[14px] text-[var(--text-primary)] hover:text-[var(--accent-primary)]"
                  >
                    {topic.title}
                  </Link>
                </ItemRow>
              ))}
            </div>
          )}
        </ContentSection>
      </div>
    </div>
  );
}
