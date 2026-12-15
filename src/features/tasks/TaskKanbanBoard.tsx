import {
  DndContext,
  PointerSensor,
  useDraggable,
  useDroppable,
  useSensor,
  useSensors,
  type DragEndEvent,
} from '@dnd-kit/core';
import { GripVertical, Pin } from 'lucide-react';
import { motion } from 'motion/react';
import { PriorityBadge } from '@/components/shared/StatusBadge';
import { Badge } from '@/components/ui/Badge';
import { Checkbox } from '@/components/ui/Primitives';
import { SpatialSurface } from '@/components/ui/SpatialSurface';
import { MOTION_SPRINGS } from '@/styles/motion';
import type { Project, Task, TaskStatus } from '@/types/domain';
import { formatDateKey } from '@/utils/dates';
import type { DateFormatOption } from '@/types/settings';

const COLUMNS: Array<{ status: TaskStatus; label: string }> = [
  { status: 'backlog', label: 'Backlog' },
  { status: 'todo', label: 'To Do' },
  { status: 'in_progress', label: 'In Progress' },
  { status: 'in_review', label: 'In Review' },
  { status: 'done', label: 'Done' },
];

export function TaskKanbanBoard({
  tasks,
  projects,
  dateFormat,
  onStatusChange,
  onEditTask,
}: {
  tasks: Task[];
  projects: Project[];
  dateFormat: DateFormatOption;
  onStatusChange: (taskId: string, nextStatus: TaskStatus) => void;
  onEditTask: (task: Task) => void;
}) {
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
  );

  const projectMap = new Map(projects.map((p) => [p.id, p.name]));

  const handleDragEnd = (event: DragEndEvent) => {
    const { active, over } = event;
    if (!over) return;
    const taskId = String(active.id);
    const targetStatus = String(over.id) as TaskStatus;
    if (COLUMNS.some((c) => c.status === targetStatus)) {
      const current = tasks.find((t) => t.id === taskId);
      if (current && current.status !== targetStatus) {
        onStatusChange(taskId, targetStatus);
      }
    }
  };

  return (
    <DndContext sensors={sensors} onDragEnd={handleDragEnd}>
      <div className="flex gap-3 overflow-x-auto pb-3">
        {COLUMNS.map((col) => {
          const colTasks = tasks.filter((t) => t.status === col.status);
          return (
            <KanbanColumn
              key={col.status}
              status={col.status}
              label={col.label}
              count={colTasks.length}
            >
              {colTasks.map((task) => (
                <DraggableTaskCard
                  key={task.id}
                  task={task}
                  projectName={task.projectId ? projectMap.get(task.projectId) : undefined}
                  dateFormat={dateFormat}
                  onStatusChange={onStatusChange}
                  onEdit={() => onEditTask(task)}
                />
              ))}
            </KanbanColumn>
          );
        })}
      </div>
    </DndContext>
  );
}

function KanbanColumn({
  status,
  label,
  count,
  children,
}: {
  status: TaskStatus;
  label: string;
  count: number;
  children: React.ReactNode;
}) {
  const { setNodeRef, isOver } = useDroppable({ id: status });

  return (
    <div
      ref={setNodeRef}
      data-testid={`kanban-col-${status}`}
      className={`w-[280px] shrink-0 rounded-[var(--radius-lg)] border p-3 space-y-2.5 transition-all duration-200 ${
        isOver
          ? 'border-[var(--accent-primary)] bg-[var(--accent-soft)] shadow-[var(--shadow-accent-glow)]'
          : 'border-[var(--border-subtle)] bg-[var(--bg-elevated)]/90'
      }`}
    >
      <div className="flex items-center justify-between px-0.5">
        <span className="text-[12px] font-semibold tracking-wide text-[var(--text-primary)]">
          {label}
        </span>
        <span className="inline-flex h-5 min-w-5 items-center justify-center rounded-full border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-1.5 font-mono text-[10.5px] tabular-nums text-[var(--text-muted)]">
          {count}
        </span>
      </div>
      <div className="space-y-2 min-h-[72px]">{children}</div>
    </div>
  );
}

function DraggableTaskCard({
  task,
  projectName,
  dateFormat,
  onStatusChange,
  onEdit,
}: {
  task: Task;
  projectName?: string;
  dateFormat: DateFormatOption;
  onStatusChange: (taskId: string, nextStatus: TaskStatus) => void;
  onEdit: () => void;
}) {
  const { attributes, listeners, setNodeRef, transform, isDragging } = useDraggable({
    id: task.id,
  });

  const style = transform
    ? { transform: `translate3d(${transform.x}px, ${transform.y}px, 0)` }
    : undefined;

  return (
    <motion.div
      ref={setNodeRef}
      style={style}
      layout={!isDragging}
      transition={MOTION_SPRINGS.crisp}
      className={isDragging ? 'opacity-75 z-20 scale-[1.015]' : ''}
    >
      <SpatialSurface
        level={isDragging ? 'floating' : 'panel'}
        interactive
        className="p-3 space-y-2.5 transition-colors"
      >
        <div className="flex items-start gap-1.5">
          <button
            type="button"
            aria-label={`Drag ${task.title}`}
            className="mt-0.5 text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-grab"
            {...listeners}
            {...attributes}
          >
            <GripVertical className="w-3.5 h-3.5" />
          </button>
          <Checkbox
            checked={task.status === 'done'}
            onCheckedChange={(checked) =>
              onStatusChange(task.id, checked ? 'done' : 'todo')
            }
            ariaLabel={`Complete ${task.title}`}
          />
          <button
            type="button"
            onClick={onEdit}
            className={`text-left text-[12.5px] leading-snug font-medium flex-1 cursor-pointer hover:text-[var(--accent-primary)] transition-colors ${
              task.status === 'done'
                ? 'line-through text-[var(--text-muted)]'
                : 'text-[var(--text-primary)]'
            }`}
          >
            {task.title}
          </button>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-1.5">
          <div className="flex flex-wrap items-center gap-1">
            <PriorityBadge priority={task.priority} />
            {projectName && <Badge variant="neutral">{projectName}</Badge>}
            {task.pinnedToday && (
              <Pin className="w-3 h-3 text-[var(--accent-primary)]" aria-label="Pinned today" />
            )}
          </div>
          {task.dueDate && (
            <span className="font-mono text-[10.5px] tabular-nums text-[var(--text-muted)]">
              {formatDateKey(task.dueDate, dateFormat)}
            </span>
          )}
        </div>

        {/* Accessible keyboard alternative to drag-and-drop */}
        <div>
          <select
            aria-label={`Move "${task.title}" to column`}
            value={task.status}
            onChange={(e) => onStatusChange(task.id, e.target.value as TaskStatus)}
            className="h-7 w-full rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 text-[11px] text-[var(--text-secondary)] focus:border-[var(--border-focus)] focus:outline-none"
          >
            {COLUMNS.map((c) => (
              <option key={c.status} value={c.status}>
                Stage: {c.label}
              </option>
            ))}
          </select>
        </div>
      </SpatialSurface>
    </motion.div>
  );
}
