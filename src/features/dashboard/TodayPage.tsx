import { Link, useNavigate } from 'react-router-dom';
import { Calendar, CheckCircle2, Plus, RefreshCw, Sun } from 'lucide-react';
import { PriorityBadge, TaskStatusBadge } from '@/components/shared/StatusBadge';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { EmptyState } from '@/components/ui/Feedback';
import { Checkbox } from '@/components/ui/Primitives';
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
    <div className="space-y-5">
      <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-3">
        <div>
          <h1 className="text-[24px] font-semibold text-[var(--text-primary)] flex items-center gap-2">
            <Sun className="w-5 h-5 text-[var(--accent-primary)]" />
            Today — {formatDateKey(todayKey, df)}
          </h1>
          <p className="text-xs text-[var(--text-secondary)]">
            Daily tasks, scheduled events, and due spaced-repetition topics.
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <Card className="lg:col-span-2 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-[15px] font-semibold">Actionable Tasks ({todayTasks.length})</h2>
            <Link to="/execution/tasks" className="text-xs text-[var(--accent-primary)] hover:underline">
              Open Tasks →
            </Link>
          </div>
          {todayTasks.length === 0 ? (
            <EmptyState
              icon={<CheckCircle2 className="w-5 h-5" />}
              title="No tasks for today."
              description="Create a task or schedule items for today to see them here."
              action={
                <Button
                  size="sm"
                  variant="primary"
                  icon={<Plus className="w-3.5 h-3.5" />}
                  onClick={() => navigate('/execution/tasks?new=1')}
                >
                  Create task
                </Button>
              }
            />
          ) : (
            <ul className="space-y-1.5">
              {todayTasks.map((t) => (
                <li
                  key={t.id}
                  className="flex items-center justify-between gap-3 rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-3 py-2"
                >
                  <Checkbox
                    checked={t.status === 'done'}
                    onCheckedChange={(checked) =>
                      updateTask.mutate({ id: t.id, patch: { status: checked ? 'done' : 'todo' } })
                    }
                    label={t.title}
                  />
                  <div className="flex items-center gap-1.5 shrink-0">
                    {isOverdueDateKey(t.dueDate, todayKey) && t.status !== 'done' && (
                      <Badge variant="error">Overdue</Badge>
                    )}
                    <TaskStatusBadge status={t.status} />
                    <PriorityBadge priority={t.priority} />
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <div className="space-y-4">
          <Card className="space-y-2.5">
            <h2 className="text-[15px] font-semibold flex items-center gap-1.5">
              <Calendar className="w-4 h-4 text-[var(--accent-primary)]" />
              Today&apos;s Events
            </h2>
            {todayEvents.length === 0 ? (
              <div className="space-y-2">
                <p className="text-xs text-[var(--text-muted)]">No scheduled events.</p>
                <Button
                  size="xs"
                  variant="secondary"
                  onClick={() => navigate('/execution/calendar')}
                >
                  Create event
                </Button>
              </div>
            ) : (
              <ul className="space-y-1.5">
                {todayEvents.map((ev) => (
                  <li
                    key={ev.id}
                    className="rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-2.5 py-2 text-xs"
                  >
                    <div className="font-medium text-[var(--text-primary)]">{ev.title}</div>
                    <div className="font-mono text-[11px] text-[var(--text-muted)]">
                      {ev.allDay ? 'All day' : `${ev.startTime ?? ''} – ${ev.endTime ?? ''}`}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card className="space-y-2.5">
            <h2 className="text-[15px] font-semibold flex items-center gap-1.5">
              <RefreshCw className="w-4 h-4 text-[var(--status-warning)]" />
              Due Revisions ({dueRevisions.length})
            </h2>
            {dueRevisions.length === 0 ? (
              <p className="text-xs text-[var(--text-muted)]">No topics due for revision today.</p>
            ) : (
              <ul className="space-y-1.5">
                {dueRevisions.map(({ trackId, trackName, topic }) => (
                  <li key={topic.id}>
                    <Link
                      to={`/learning/revision?topic=${topic.id}&track=${trackId}`}
                      className="block rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-2.5 py-2 hover:bg-[var(--bg-hover)] text-xs"
                    >
                      <div className="font-medium text-[var(--text-primary)]">{topic.title}</div>
                      <div className="text-[11px] text-[var(--text-muted)]">{trackName}</div>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}
