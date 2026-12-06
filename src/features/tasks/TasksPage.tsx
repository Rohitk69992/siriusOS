import { useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  CheckSquare,
  Copy,
  Pin,
  Plus,
  Repeat,
  Trash2,
} from 'lucide-react';
import { PriorityBadge, TaskStatusBadge } from '@/components/shared/StatusBadge';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { EmptyState } from '@/components/ui/Feedback';
import { Input, NativeSelect } from '@/components/ui/Input';
import { Checkbox } from '@/components/ui/Primitives';
import {
  useWorkspaceMutation,
  useWorkspacePreferences,
  useWorkspaceSnapshot,
} from '@/hooks/useWorkspaceData';
import { workspaceService } from '@/services/mock/mockWorkspaceService';
import { useUIStore } from '@/stores/useUIStore';
import type { Priority, Task, TaskStatus } from '@/types/domain';
import type { TaskFilters } from '@/types/settings';
import { addDaysToDateKey, compareDateKeys, formatDateKey, getTodayDateKey, isOverdueDateKey } from '@/utils/dates';
import { TaskKanbanBoard } from './TaskKanbanBoard';
import { TaskModal } from './TaskModal';

const PRIORITY_RANK: Record<Priority, number> = {
  urgent: 4,
  high: 3,
  medium: 2,
  low: 1,
  none: 0,
};

const TASK_VIEWS: Array<{ id: TaskFilters['view']; label: string }> = [
  { id: 'all', label: 'All Tasks' },
  { id: 'today', label: 'Today' },
  { id: 'upcoming', label: 'Upcoming' },
  { id: 'overdue', label: 'Overdue' },
  { id: 'backlog', label: 'Backlog' },
  { id: 'recurring', label: 'Recurring' },
  { id: 'completed', label: 'Completed' },
  { id: 'kanban', label: 'Kanban Board' },
];

export function TasksPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const { data: snapshot } = useWorkspaceSnapshot();
  const { data: prefs } = useWorkspacePreferences();
  const filters = useUIStore((s) => s.taskFilters);
  const setFilters = useUIStore((s) => s.setTaskFilters);
  const inspectItem = useUIStore((s) => s.inspectItem);
  const pushToast = useUIStore((s) => s.pushToast);

  const [quickTitle, setQuickTitle] = useState('');
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [modalOpen, setModalOpen] = useState(false);
  const [editingTask, setEditingTask] = useState<Task | null>(null);

  useEffect(() => {
    if (searchParams.get('new') === '1') {
      setEditingTask(null);
      setModalOpen(true);
      searchParams.delete('new');
      setSearchParams(searchParams, { replace: true });
    }
  }, [searchParams, setSearchParams]);

  const createTask = useWorkspaceMutation((p: Parameters<typeof workspaceService.createTask>[0]) =>
    workspaceService.createTask(p),
  );
  const updateTask = useWorkspaceMutation(
    ({ id, patch }: { id: string; patch: Partial<Task> }) => workspaceService.updateTask(id, patch),
  );
  const deleteTask = useWorkspaceMutation((id: string) => workspaceService.softDeleteTask(id));
  const restoreTask = useWorkspaceMutation((id: string) =>
    workspaceService.restoreEntity('task', id),
  );

  const tz = prefs?.timezone ?? 'Asia/Kolkata';
  const df = prefs?.dateFormat ?? 'DD MMM YYYY';
  const todayKey = getTodayDateKey(tz);
  const nextWeekKey = addDaysToDateKey(todayKey, 7);

  const filteredTasks = useMemo(() => {
    if (!snapshot) return [];
    const q = filters.search.trim().toLowerCase();

    const list = snapshot.tasks.filter((t) => {
      if (t.deletedAt || t.archivedAt) return false;
      if (filters.priority !== 'all' && t.priority !== filters.priority) return false;
      if (filters.projectId !== 'all' && t.projectId !== filters.projectId) return false;
      if (filters.status !== 'all' && t.status !== filters.status) return false;

      if (filters.view === 'today') {
        if (t.status === 'done') return false;
        if (t.dueDate !== todayKey && t.scheduledDate !== todayKey && !t.pinnedToday) return false;
      } else if (filters.view === 'upcoming') {
        if (t.status === 'done' || !t.dueDate) return false;
        if (compareDateKeys(t.dueDate, todayKey) < 0 || compareDateKeys(t.dueDate, nextWeekKey) > 0) {
          return false;
        }
      } else if (filters.view === 'overdue') {
        if (t.status === 'done' || !isOverdueDateKey(t.dueDate, todayKey)) return false;
      } else if (filters.view === 'backlog') {
        if (t.status !== 'backlog') return false;
      } else if (filters.view === 'completed') {
        if (t.status !== 'done') return false;
      } else if (filters.view === 'recurring') {
        if (!t.recurrence) return false;
      }

      if (q && !t.title.toLowerCase().includes(q) && !t.description.toLowerCase().includes(q)) {
        return false;
      }
      return true;
    });

    list.sort((a, b) => {
      let cmp = 0;
      if (filters.sortBy === 'priority') {
        cmp = PRIORITY_RANK[a.priority] - PRIORITY_RANK[b.priority];
      } else if (filters.sortBy === 'dueDate') {
        cmp = (a.dueDate ?? '9999-99-99').localeCompare(b.dueDate ?? '9999-99-99');
      } else if (filters.sortBy === 'title') {
        cmp = a.title.localeCompare(b.title);
      } else if (filters.sortBy === 'updatedAt') {
        cmp = a.updatedAt.localeCompare(b.updatedAt);
      } else {
        cmp = a.sortOrder - b.sortOrder;
      }
      return filters.sortDir === 'asc' ? cmp : -cmp;
    });

    return list;
  }, [snapshot, filters, todayKey, nextWeekKey]);

  if (!snapshot) return null;

  const projects = snapshot.projects.filter((p) => !p.deletedAt);
  const projectMap = new Map(projects.map((p) => [p.id, p]));

  const handleQuickCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!quickTitle.trim()) return;
    await createTask.mutateAsync({
      title: quickTitle.trim(),
      description: '',
      status: filters.view === 'backlog' ? 'backlog' : 'todo',
      priority: 'medium',
      dueDate: todayKey,
      scheduledDate: todayKey,
      subtasks: [],
      dependencyIds: [],
      projectId: filters.projectId !== 'all' ? filters.projectId : null,
      goalId: null,
      learningTopicId: null,
      resourceIds: [],
      noteIds: [],
      tagIds: [],
      pinnedToday: false,
      sortOrder: snapshot.tasks.length,
    });
    setQuickTitle('');
    pushToast({ title: 'Task added', variant: 'success' });
  };

  const handleBulkAction = async (action: 'done' | 'priority_high' | 'delete') => {
    for (const id of selectedIds) {
      if (action === 'done') {
        await updateTask.mutateAsync({ id, patch: { status: 'done' } });
      } else if (action === 'priority_high') {
        await updateTask.mutateAsync({ id, patch: { priority: 'high' } });
      } else {
        await deleteTask.mutateAsync(id);
      }
    }
    setSelectedIds([]);
    pushToast({ title: 'Updated selected tasks', variant: 'success' });
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-[var(--border-subtle)] pb-3">
        <div>
          <h1 className="text-[24px] font-semibold text-[var(--text-primary)] flex items-center gap-2">
            <CheckSquare className="w-5 h-5 text-[var(--accent-primary)]" />
            Tasks
          </h1>
          <p className="text-xs text-[var(--text-secondary)]">
            Keyboard-first execution across Today, Upcoming, Overdue, Backlog, Recurring, and Kanban.
          </p>
        </div>

        <Button
          size="sm"
          variant="primary"
          icon={<Plus className="w-3.5 h-3.5" />}
          onClick={() => {
            setEditingTask(null);
            setModalOpen(true);
          }}
        >
          New Task
        </Button>
      </div>

      {/* View Switcher Tabs */}
      <div className="flex flex-wrap gap-1.5">
        {TASK_VIEWS.map((v) => (
          <button
            key={v.id}
            type="button"
            onClick={() => setFilters({ view: v.id })}
            className={`rounded-[6px] border px-2.5 py-1 text-xs font-medium cursor-pointer transition-colors ${
              filters.view === v.id
                ? 'bg-[var(--accent-soft)] border-[var(--accent-border)] text-[var(--accent-primary)]'
                : 'bg-[var(--bg-surface)] border-[var(--border-primary)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
            }`}
          >
            {v.label}
          </button>
        ))}
      </div>

      {/* Quick Create & Filter Bar */}
      <Card padding="sm" className="space-y-2.5">
        <form onSubmit={handleQuickCreate} className="flex items-center gap-2">
          <input
            type="text"
            value={quickTitle}
            onChange={(e) => setQuickTitle(e.target.value)}
            placeholder="Quick create task (press Enter)…"
            aria-label="Quick create task title"
            className="h-8.5 flex-1 rounded-[6px] border border-[var(--border-primary)] bg-[var(--bg-app)] px-3 text-[13px] text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:border-[var(--accent-primary)] focus:outline-none"
          />
          <Button type="submit" size="sm" variant="secondary" disabled={!quickTitle.trim()}>
            Add Task
          </Button>
        </form>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex-1 min-w-[180px]">
            <Input
              placeholder="Filter tasks…"
              aria-label="Filter tasks"
              value={filters.search}
              onChange={(e) => setFilters({ search: e.target.value })}
            />
          </div>
          <NativeSelect
            aria-label="Filter tasks by priority"
            value={filters.priority}
            onChange={(e) => setFilters({ priority: e.target.value as typeof filters.priority })}
          >
            <option value="all">All Priorities</option>
            <option value="urgent">Urgent</option>
            <option value="high">High</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
          </NativeSelect>
          <NativeSelect
            aria-label="Filter tasks by project"
            value={filters.projectId}
            onChange={(e) => setFilters({ projectId: e.target.value })}
          >
            <option value="all">All Projects</option>
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </NativeSelect>
          <NativeSelect
            aria-label="Sort tasks"
            value={`${filters.sortBy}:${filters.sortDir}`}
            onChange={(e) => {
              const [sortBy, sortDir] = e.target.value.split(':') as [
                typeof filters.sortBy,
                typeof filters.sortDir,
              ];
              setFilters({ sortBy, sortDir });
            }}
          >
            <option value="sortOrder:asc">Manual Order</option>
            <option value="priority:desc">Highest Priority</option>
            <option value="dueDate:asc">Earliest Due Date</option>
            <option value="updatedAt:desc">Recently Updated</option>
          </NativeSelect>
        </div>

        {selectedIds.length > 0 && (
          <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-[var(--border-subtle)] text-xs">
            <span className="font-medium text-[var(--text-primary)]">
              {selectedIds.length} selected:
            </span>
            <Button size="xs" variant="secondary" onClick={() => void handleBulkAction('done')}>
              Mark Done
            </Button>
            <Button size="xs" variant="secondary" onClick={() => void handleBulkAction('priority_high')}>
              Set High Priority
            </Button>
            <Button size="xs" variant="danger" onClick={() => void handleBulkAction('delete')}>
              Move to Trash
            </Button>
          </div>
        )}
      </Card>

      {/* Main Content */}
      {filters.view === 'kanban' ? (
        <TaskKanbanBoard
          tasks={filteredTasks}
          projects={projects}
          dateFormat={df}
          onStatusChange={(id, status) => updateTask.mutate({ id, patch: { status } })}
          onEditTask={(t) => {
            setEditingTask(t);
            setModalOpen(true);
          }}
        />
      ) : filteredTasks.length === 0 ? (
        <EmptyState
          icon={<CheckSquare className="w-5 h-5" />}
          title={
            snapshot.tasks.filter((t) => !t.deletedAt).length === 0
              ? 'No tasks created yet.'
              : 'No tasks in this view'
          }
          description="Create a task above or open the full task form to assign priorities, dates, and projects."
          action={
            <Button
              size="sm"
              variant="primary"
              icon={<Plus className="w-3.5 h-3.5" />}
              onClick={() => {
                setEditingTask(null);
                setModalOpen(true);
              }}
            >
              Create task
            </Button>
          }
        />
      ) : (
        <Card padding="none">
          <ul className="divide-y divide-[var(--border-subtle)]">
            {filteredTasks.map((task) => {
              const proj = task.projectId ? projectMap.get(task.projectId) : undefined;
              const isSelected = selectedIds.includes(task.id);
              const overdue =
                task.status !== 'done' && isOverdueDateKey(task.dueDate, todayKey);
              return (
                <li
                  key={task.id}
                  className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 px-3 py-2.5 hover:bg-[var(--bg-hover)]"
                >
                  <div className="flex items-start sm:items-center gap-2.5 min-w-0">
                    <Checkbox
                      checked={isSelected}
                      onCheckedChange={(checked) =>
                        setSelectedIds((prev) =>
                          checked ? [...prev, task.id] : prev.filter((x) => x !== task.id),
                        )
                      }
                      ariaLabel={`Select ${task.title}`}
                    />
                    <Checkbox
                      checked={task.status === 'done'}
                      onCheckedChange={(checked) =>
                        updateTask.mutate({
                          id: task.id,
                          patch: { status: checked ? 'done' : 'todo' },
                        })
                      }
                      ariaLabel={`Mark ${task.title} done`}
                    />
                    <div className="min-w-0">
                      <button
                        type="button"
                        onClick={() => {
                          setEditingTask(task);
                          setModalOpen(true);
                        }}
                        className={`text-left text-[13.5px] font-medium hover:text-[var(--accent-primary)] cursor-pointer block truncate ${
                          task.status === 'done'
                            ? 'line-through text-[var(--text-muted)]'
                            : 'text-[var(--text-primary)]'
                        }`}
                      >
                        {task.title}
                      </button>
                      <div className="flex flex-wrap items-center gap-1.5 mt-0.5 text-[11px] text-[var(--text-muted)]">
                        {proj && <Badge variant="neutral">{proj.name}</Badge>}
                        {task.recurrence && (
                          <span className="inline-flex items-center gap-0.5 font-mono">
                            <Repeat className="w-3 h-3" /> {task.recurrence.frequency}
                          </span>
                        )}
                        {task.subtasks.length > 0 && (
                          <span className="font-mono">
                            {task.subtasks.filter((s) => s.completed).length}/{task.subtasks.length} subtasks
                          </span>
                        )}
                      </div>
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                    {overdue && <Badge variant="error">Overdue</Badge>}
                    {task.dueDate && (
                      <span className="font-mono text-[11px] text-[var(--text-muted)]">
                        {formatDateKey(task.dueDate, df)}
                      </span>
                    )}
                    <select
                      aria-label={`Status for ${task.title}`}
                      value={task.status}
                      onChange={(e) =>
                        updateTask.mutate({
                          id: task.id,
                          patch: { status: e.target.value as TaskStatus },
                        })
                      }
                      className="h-7 rounded border border-[var(--border-primary)] bg-[var(--bg-app)] px-1.5 text-[11px] text-[var(--text-primary)]"
                    >
                      <option value="backlog">Backlog</option>
                      <option value="todo">To Do</option>
                      <option value="in_progress">In Progress</option>
                      <option value="in_review">In Review</option>
                      <option value="done">Done</option>
                    </select>
                    <TaskStatusBadge status={task.status} />
                    <PriorityBadge priority={task.priority} />
                    <button
                      type="button"
                      aria-label={`Pin ${task.title} to Today`}
                      onClick={() =>
                        updateTask.mutate({ id: task.id, patch: { pinnedToday: !task.pinnedToday } })
                      }
                      className="p-1 rounded hover:bg-[var(--bg-elevated)] cursor-pointer"
                    >
                      <Pin
                        className={`w-3.5 h-3.5 ${
                          task.pinnedToday ? 'text-[var(--accent-primary)]' : 'text-[var(--text-muted)]'
                        }`}
                      />
                    </button>
                    <Button
                      size="xs"
                      variant="ghost"
                      title="Duplicate task"
                      icon={<Copy className="w-3.5 h-3.5" />}
                      onClick={() =>
                        createTask.mutate({
                          ...task,
                          title: `${task.title} (Copy)`,
                          status: 'todo',
                          completedAt: null,
                        })
                      }
                    />
                    <Button
                      size="xs"
                      variant="ghost"
                      onClick={() => inspectItem({ type: 'task', id: task.id })}
                    >
                      Inspect
                    </Button>
                    <Button
                      size="xs"
                      variant="ghost"
                      aria-label={`Delete ${task.title}`}
                      icon={<Trash2 className="w-3.5 h-3.5 text-[var(--status-error)]" />}
                      onClick={async () => {
                        await deleteTask.mutateAsync(task.id);
                        pushToast({
                          title: 'Moved task to Trash',
                          variant: 'info',
                          actionLabel: 'Undo',
                          onAction: () => restoreTask.mutate(task.id),
                        });
                      }}
                    />
                  </div>
                </li>
              );
            })}
          </ul>
        </Card>
      )}

      <TaskModal open={modalOpen} onOpenChange={setModalOpen} editing={editingTask} />
    </div>
  );
}
