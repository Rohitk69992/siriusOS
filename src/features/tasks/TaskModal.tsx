import { useEffect, useState } from 'react';
import { Plus, Trash2 } from 'lucide-react';
import { Button } from '@/components/ui/Button';
import { Dialog } from '@/components/ui/Dialog';
import { Input, NativeSelect, Textarea } from '@/components/ui/Input';
import { Checkbox } from '@/components/ui/Primitives';
import { useWorkspaceMutation, useWorkspaceSnapshot } from '@/hooks/useWorkspaceData';
import { workspaceService } from '@/services/mock/mockWorkspaceService';
import { useUIStore } from '@/stores/useUIStore';
import type { Priority, RecurrenceConfig, Subtask, Task, TaskStatus } from '@/types/domain';
import { getTodayDateKey } from '@/utils/dates';
import { generateId } from '@/utils/uuid';

export function TaskModal({
  open,
  onOpenChange,
  editing,
  defaultProjectId,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  editing?: Task | null;
  defaultProjectId?: string | null;
}) {
  const { data: snapshot } = useWorkspaceSnapshot();
  const pushToast = useUIStore((s) => s.pushToast);

  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [status, setStatus] = useState<TaskStatus>('todo');
  const [priority, setPriority] = useState<Priority>('medium');
  const [dueDate, setDueDate] = useState('');
  const [scheduledDate, setScheduledDate] = useState('');
  const [estimatedMinutes, setEstimatedMinutes] = useState('');
  const [projectId, setProjectId] = useState('');
  const [goalId, setGoalId] = useState('');
  const [learningTopicId, setLearningTopicId] = useState('');
  const [pinnedToday, setPinnedToday] = useState(false);
  const [subtasks, setSubtasks] = useState<Subtask[]>([]);
  const [newSubtask, setNewSubtask] = useState('');
  const [dependencyIds, setDependencyIds] = useState<string[]>([]);
  const [recurrenceFreq, setRecurrenceFreq] = useState<'none' | 'daily' | 'weekly' | 'monthly'>('none');
  const [recurrenceInterval, setRecurrenceInterval] = useState('1');
  const [error, setError] = useState<string | null>(null);

  const createTask = useWorkspaceMutation((p: Parameters<typeof workspaceService.createTask>[0]) =>
    workspaceService.createTask(p),
  );
  const updateTask = useWorkspaceMutation(
    ({ id, patch }: { id: string; patch: Partial<Task> }) => workspaceService.updateTask(id, patch),
  );

  useEffect(() => {
    if (!open) return;
    setError(null);
    if (editing) {
      setTitle(editing.title);
      setDescription(editing.description);
      setStatus(editing.status);
      setPriority(editing.priority);
      setDueDate(editing.dueDate ?? '');
      setScheduledDate(editing.scheduledDate ?? '');
      setEstimatedMinutes(editing.estimatedMinutes ? String(editing.estimatedMinutes) : '');
      setProjectId(editing.projectId ?? '');
      setGoalId(editing.goalId ?? '');
      setLearningTopicId(editing.learningTopicId ?? '');
      setPinnedToday(editing.pinnedToday);
      setSubtasks(editing.subtasks);
      setDependencyIds(editing.dependencyIds);
      setRecurrenceFreq(editing.recurrence?.frequency ?? 'none');
      setRecurrenceInterval(String(editing.recurrence?.interval ?? 1));
    } else {
      const today = getTodayDateKey();
      setTitle('');
      setDescription('');
      setStatus('todo');
      setPriority('medium');
      setDueDate(today);
      setScheduledDate(today);
      setEstimatedMinutes('30');
      setProjectId(defaultProjectId ?? '');
      setGoalId('');
      setLearningTopicId('');
      setPinnedToday(false);
      setSubtasks([]);
      setDependencyIds([]);
      setRecurrenceFreq('none');
      setRecurrenceInterval('1');
    }
  }, [open, editing, defaultProjectId]);

  if (!snapshot) return null;

  const projects = snapshot.projects.filter((p) => !p.deletedAt);
  const goals = snapshot.goals.filter((g) => !g.deletedAt);
  const allTopics = snapshot.learningTracks
    .filter((tr) => !tr.deletedAt)
    .flatMap((tr) => tr.modules.flatMap((m) => m.topics.map((tp) => ({ track: tr.name, topic: tp }))));
  const otherTasks = snapshot.tasks.filter((t) => !t.deletedAt && t.id !== editing?.id);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim()) {
      setError('Task title is required.');
      return;
    }

    const recurrence: RecurrenceConfig | null =
      recurrenceFreq === 'none'
        ? null
        : {
            frequency: recurrenceFreq,
            interval: Math.max(1, Number(recurrenceInterval) || 1),
            lastGeneratedDate: editing?.recurrence?.lastGeneratedDate ?? dueDate ?? getTodayDateKey(),
          };

    try {
      const payload = {
        title: title.trim(),
        description: description.trim(),
        status,
        priority,
        dueDate: dueDate || null,
        scheduledDate: scheduledDate || null,
        estimatedMinutes: estimatedMinutes ? Number(estimatedMinutes) : undefined,
        projectId: projectId || null,
        goalId: goalId || null,
        learningTopicId: learningTopicId || null,
        pinnedToday,
        subtasks,
        dependencyIds,
        recurrence,
      };

      if (editing) {
        await updateTask.mutateAsync({ id: editing.id, patch: payload });
        pushToast({ title: 'Task updated', variant: 'success' });
      } else {
        await createTask.mutateAsync({
          ...payload,
          resourceIds: [],
          noteIds: [],
          tagIds: [],
          sortOrder: snapshot.tasks.length,
        });
        pushToast({ title: 'Task created', variant: 'success' });
      }
      onOpenChange(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to save task.');
    }
  };

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={editing ? 'Edit Task' : 'Create Task'}
      maxWidth="lg"
    >
      <form onSubmit={handleSubmit} className="space-y-3">
        <Input
          label="Task Title"
          placeholder="e.g., Implement scaled dot-product attention test"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          error={error ?? undefined}
          autoFocus
        />

        <Textarea
          label="Description"
          rows={2}
          value={description}
          onChange={(e) => setDescription(e.target.value)}
          placeholder="Notes, acceptance criteria, or context..."
        />

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
          <NativeSelect
            label="Status"
            value={status}
            onChange={(e) => setStatus(e.target.value as TaskStatus)}
          >
            <option value="backlog">Backlog</option>
            <option value="todo">To Do</option>
            <option value="in_progress">In Progress</option>
            <option value="in_review">In Review</option>
            <option value="done">Done</option>
          </NativeSelect>

          <NativeSelect
            label="Priority"
            value={priority}
            onChange={(e) => setPriority(e.target.value as Priority)}
          >
            <option value="urgent">Urgent</option>
            <option value="high">High</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
            <option value="none">None</option>
          </NativeSelect>

          <Input
            label="Due Date"
            type="date"
            value={dueDate}
            onChange={(e) => setDueDate(e.target.value)}
          />

          <Input
            label="Estimate (min)"
            type="number"
            min={1}
            value={estimatedMinutes}
            onChange={(e) => setEstimatedMinutes(e.target.value)}
          />
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
          <NativeSelect
            label="Project"
            value={projectId}
            onChange={(e) => setProjectId(e.target.value)}
          >
            <option value="">None</option>
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </NativeSelect>

          <NativeSelect
            label="Goal"
            value={goalId}
            onChange={(e) => setGoalId(e.target.value)}
          >
            <option value="">None</option>
            {goals.map((g) => (
              <option key={g.id} value={g.id}>
                {g.title}
              </option>
            ))}
          </NativeSelect>

          <NativeSelect
            label="Learning Topic"
            value={learningTopicId}
            onChange={(e) => setLearningTopicId(e.target.value)}
          >
            <option value="">None</option>
            {allTopics.map(({ track, topic }) => (
              <option key={topic.id} value={topic.id}>
                {track} — {topic.title}
              </option>
            ))}
          </NativeSelect>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 items-end">
          <NativeSelect
            label="Recurrence (evaluated locally on startup)"
            value={recurrenceFreq}
            onChange={(e) =>
              setRecurrenceFreq(e.target.value as 'none' | 'daily' | 'weekly' | 'monthly')
            }
          >
            <option value="none">Does not repeat</option>
            <option value="daily">Daily</option>
            <option value="weekly">Weekly</option>
            <option value="monthly">Monthly</option>
          </NativeSelect>

          {recurrenceFreq !== 'none' && (
            <Input
              label="Repeat Interval"
              type="number"
              min={1}
              value={recurrenceInterval}
              onChange={(e) => setRecurrenceInterval(e.target.value)}
            />
          )}
        </div>

        <Checkbox
          checked={pinnedToday}
          onCheckedChange={setPinnedToday}
          label="Pin as high-priority focus on Home Today's Priorities"
        />

        {/* Subtasks */}
        <div className="space-y-2 border-t border-[var(--border-subtle)] pt-3">
          <span className="text-xs font-semibold text-[var(--text-secondary)]">Subtasks</span>
          <div className="space-y-1">
            {subtasks.map((st) => (
              <div key={st.id} className="flex items-center justify-between gap-2 text-xs">
                <Checkbox
                  checked={st.completed}
                  onCheckedChange={(checked) =>
                    setSubtasks((prev) =>
                      prev.map((x) => (x.id === st.id ? { ...x, completed: checked } : x)),
                    )
                  }
                  label={st.title}
                />
                <button
                  type="button"
                  onClick={() => setSubtasks((prev) => prev.filter((x) => x.id !== st.id))}
                  className="text-[var(--text-muted)] hover:text-[var(--status-error)] cursor-pointer"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            ))}
          </div>
          <div className="flex gap-1.5">
            <input
              type="text"
              value={newSubtask}
              onChange={(e) => setNewSubtask(e.target.value)}
              placeholder="Add subtask step…"
              className="h-7.5 flex-1 rounded-[5px] border border-[var(--border-primary)] bg-[var(--bg-app)] px-2 text-xs text-[var(--text-primary)]"
            />
            <Button
              size="xs"
              variant="secondary"
              icon={<Plus className="w-3 h-3" />}
              onClick={() => {
                if (!newSubtask.trim()) return;
                setSubtasks((prev) => [
                  ...prev,
                  { id: generateId(), title: newSubtask.trim(), completed: false },
                ]);
                setNewSubtask('');
              }}
            >
              Add
            </Button>
          </div>
        </div>

        {/* Dependencies */}
        {otherTasks.length > 0 && (
          <div className="space-y-1 border-t border-[var(--border-subtle)] pt-3">
            <span className="text-xs font-semibold text-[var(--text-secondary)]">
              Blocked By (Dependencies — cycle protected)
            </span>
            <div className="flex flex-wrap gap-1.5 max-h-24 overflow-y-auto">
              {otherTasks.slice(0, 12).map((ot) => {
                const active = dependencyIds.includes(ot.id);
                return (
                  <button
                    key={ot.id}
                    type="button"
                    onClick={() =>
                      setDependencyIds((prev) =>
                        active ? prev.filter((id) => id !== ot.id) : [...prev, ot.id],
                      )
                    }
                    className={`rounded px-2 py-0.5 text-[11px] border cursor-pointer ${
                      active
                        ? 'bg-[var(--accent-soft)] border-[var(--accent-border)] text-[var(--accent-primary)]'
                        : 'border-[var(--border-primary)] text-[var(--text-secondary)]'
                    }`}
                  >
                    {ot.title}
                  </button>
                );
              })}
            </div>
          </div>
        )}

        <div className="flex justify-end gap-2 pt-3 border-t border-[var(--border-subtle)]">
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button type="submit" variant="primary">
            {editing ? 'Save Task' : 'Create Task'}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
