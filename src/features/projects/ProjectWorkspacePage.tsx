import { useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { ArrowLeft, Plus } from 'lucide-react';
import { BacklinksPanel } from '@/components/shared/BacklinksPanel';
import { PriorityBadge, TaskStatusBadge } from '@/components/shared/StatusBadge';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Input, NativeSelect, Textarea } from '@/components/ui/Input';
import { Checkbox, Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/Primitives';
import { SpatialSurface } from '@/components/ui/SpatialSurface';
import { MinimalEmptyState, SectionDivider } from '@/components/ui/WorkspacePrimitives';
import { TaskKanbanBoard } from '@/features/tasks/TaskKanbanBoard';
import { TaskModal } from '@/features/tasks/TaskModal';
import {
  useWorkspaceMutation,
  useWorkspacePreferences,
  useWorkspaceSnapshot,
} from '@/hooks/useWorkspaceData';
import { workspaceService } from '@/services/workspace';
import type { Project, ProjectStatus, Task } from '@/types/domain';
import { formatDateKey, formatTimestamp } from '@/utils/dates';
import { calculateProjectProgress } from '@/utils/progress';
import { generateId } from '@/utils/uuid';

export function ProjectWorkspacePage() {
  const { projectId } = useParams<{ projectId: string }>();
  const navigate = useNavigate();
  const { data: snapshot } = useWorkspaceSnapshot();
  const { data: prefs } = useWorkspacePreferences();

  const [activeTab, setActiveTab] = useState('overview');
  const [taskModalOpen, setTaskModalOpen] = useState(false);
  const [editingTask, setEditingTask] = useState<Task | null>(null);
  const [newMilestoneTitle, setNewMilestoneTitle] = useState('');
  const [newMilestoneDate, setNewMilestoneDate] = useState('');
  const [logTitle, setLogTitle] = useState('');
  const [logContent, setLogContent] = useState('');
  const [expTitle, setExpTitle] = useState('');
  const [expHypo, setExpHypo] = useState('');

  const updateProject = useWorkspaceMutation(
    ({ id, patch }: { id: string; patch: Partial<Project> }) =>
      workspaceService.updateProject(id, patch),
  );
  const updateTask = useWorkspaceMutation(
    ({ id, patch }: { id: string; patch: Partial<Task> }) => workspaceService.updateTask(id, patch),
  );
  const createNote = useWorkspaceMutation((p: Parameters<typeof workspaceService.createNote>[0]) =>
    workspaceService.createNote(p),
  );

  if (!snapshot) return null;

  const project = snapshot.projects.find((p) => p.id === projectId && !p.deletedAt);
  if (!project) {
    return (
      <MinimalEmptyState
        title="Project not found"
        action={
          <Button size="sm" variant="secondary" onClick={() => navigate('/execution/projects')}>
            Back to Projects
          </Button>
        }
      />
    );
  }

  const tz = prefs?.timezone ?? 'Asia/Kolkata';
  const df = prefs?.dateFormat ?? 'DD MMM YYYY';
  const projectTasks = snapshot.tasks.filter(
    (t) => !t.deletedAt && t.projectId === project.id,
  );
  const linkedResources = snapshot.resources.filter(
    (r) =>
      !r.deletedAt &&
      (project.resourceIds.includes(r.id) || r.relatedProjectIds.includes(project.id)),
  );
  const linkedNotes = snapshot.notes.filter(
    (n) =>
      !n.deletedAt &&
      (project.noteIds.includes(n.id) || n.linkedProjectIds.includes(project.id)),
  );

  const prog = calculateProjectProgress(project, snapshot.tasks);

  return (
    <div className="space-y-5">
      <SpatialSurface
        level="panel"
        className="p-4 flex flex-wrap items-center justify-between gap-3"
      >
        <div className="flex items-center gap-2 min-w-0">
          <Button
            size="sm"
            variant="ghost"
            icon={<ArrowLeft className="w-4 h-4" />}
            onClick={() => navigate('/execution/projects')}
          >
            Projects
          </Button>
          <span className="text-[var(--text-muted)]">/</span>
          <h1 className="text-[20px] font-semibold text-[var(--text-primary)] truncate">
            {project.name}
          </h1>
          <Badge variant="accent">{project.category}</Badge>
        </div>

        <div className="flex items-center gap-2">
          <NativeSelect
            aria-label="Project status"
            value={project.status}
            onChange={(e) =>
              updateProject.mutate({
                id: project.id,
                patch: { status: e.target.value as ProjectStatus },
              })
            }
          >
            <option value="planning">Planning</option>
            <option value="active">Active</option>
            <option value="on_hold">On Hold</option>
            <option value="completed">Completed</option>
            <option value="archived">Archived</option>
          </NativeSelect>
          <Button
            size="sm"
            variant="primary"
            icon={<Plus className="w-3.5 h-3.5" />}
            onClick={() => {
              setEditingTask(null);
              setTaskModalOpen(true);
            }}
          >
            Add Task
          </Button>
        </div>
      </SpatialSurface>

      <Tabs value={activeTab} onValueChange={setActiveTab}>
        <TabsList>
          <TabsTrigger value="overview">Overview</TabsTrigger>
          <TabsTrigger value="tasks">Tasks ({projectTasks.length})</TabsTrigger>
          <TabsTrigger value="kanban">Kanban</TabsTrigger>
          <TabsTrigger value="timeline">Timeline</TabsTrigger>
          <TabsTrigger value="milestones">Milestones ({project.milestones.length})</TabsTrigger>
          <TabsTrigger value="docs">Documentation ({linkedNotes.length})</TabsTrigger>
          <TabsTrigger value="resources">Resources ({linkedResources.length})</TabsTrigger>
          <TabsTrigger value="experiments">Experiments ({project.experiments.length})</TabsTrigger>
          <TabsTrigger value="activity">Activity ({project.logs.length})</TabsTrigger>
        </TabsList>

        <TabsContent value="overview" className="pt-5 space-y-6">
          <div className="grid grid-cols-1 lg:grid-cols-[1fr_300px] gap-6 items-start">
            <SpatialSurface level="workspace" className="p-5 space-y-5">
              <div className="space-y-2">
                <h2 className="text-[12px] font-medium uppercase tracking-[0.08em] text-[var(--text-muted)]">
                  Objective &amp; Scope
                </h2>
                <p className="text-[14.5px] leading-relaxed text-[var(--text-primary)]">{project.objective || '—'}</p>
                {project.description && (
                  <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
                    {project.description}
                  </p>
                )}
              </div>

              <SectionDivider />

              <div className="space-y-3">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-medium text-[var(--text-primary)] tabular-nums">
                    Calculated Progress · {prog.percentage}%
                  </span>
                  <span className="text-[var(--text-muted)]">{prog.explanation}</span>
                </div>
                <div className="h-1.5 rounded-full bg-[var(--bg-surface)] overflow-hidden">
                  <div
                    className="h-full bg-gradient-to-r from-[var(--accent-primary)] to-[var(--accent-cyan)] transition-all"
                    style={{ width: `${prog.percentage}%` }}
                  />
                </div>
                <div className="flex flex-wrap items-center gap-3 pt-1">
                  <NativeSelect
                    label="Progress Basis"
                    value={project.progressMode}
                    onChange={(e) =>
                      updateProject.mutate({
                        id: project.id,
                        patch: { progressMode: e.target.value as Project['progressMode'] },
                      })
                    }
                  >
                    <option value="tasks">Derived from Linked Tasks</option>
                    <option value="milestones">Derived from Milestones</option>
                    <option value="manual">Manual Override (Explicit)</option>
                  </NativeSelect>
                  {project.progressMode === 'manual' && (
                    <Input
                      label="Manual %"
                      type="number"
                      min={0}
                      max={100}
                      value={String(project.manualProgressPct ?? 0)}
                      onChange={(e) =>
                        updateProject.mutate({
                          id: project.id,
                          patch: { manualProgressPct: Number(e.target.value) },
                        })
                      }
                    />
                  )}
                </div>
              </div>
            </SpatialSurface>

            <SpatialSurface level="panel" className="p-4">
              <BacklinksPanel entityType="project" entityId={project.id} />
            </SpatialSurface>
          </div>
        </TabsContent>

        <TabsContent value="tasks" className="pt-4">
          {projectTasks.length === 0 ? (
            <SpatialSurface level="workspace" className="p-6 text-xs text-[var(--text-muted)] text-center">
              No tasks linked to this project yet.
            </SpatialSurface>
          ) : (
            <SpatialSurface level="workspace">
              <ul className="divide-y divide-[var(--border-subtle)]">
                {projectTasks.map((t) => (
                  <li
                    key={t.id}
                    className="flex items-center justify-between gap-3 px-4 py-2.5 hover:bg-[var(--bg-hover)] text-xs transition-colors"
                  >
                    <Checkbox
                      checked={t.status === 'done'}
                      onCheckedChange={(checked) =>
                        updateTask.mutate({ id: t.id, patch: { status: checked ? 'done' : 'todo' } })
                      }
                      label={t.title}
                    />
                    <div className="flex items-center gap-2">
                      <TaskStatusBadge status={t.status} />
                      <PriorityBadge priority={t.priority} />
                      <Button
                        size="xs"
                        variant="ghost"
                        onClick={() => {
                          setEditingTask(t);
                          setTaskModalOpen(true);
                        }}
                      >
                        Edit
                      </Button>
                    </div>
                  </li>
                ))}
              </ul>
            </SpatialSurface>
          )}
        </TabsContent>

        <TabsContent value="kanban" className="pt-4">
          <TaskKanbanBoard
            tasks={projectTasks}
            projects={snapshot.projects}
            dateFormat={df}
            onStatusChange={(id, status) => updateTask.mutate({ id, patch: { status } })}
            onEditTask={(t) => {
              setEditingTask(t);
              setTaskModalOpen(true);
            }}
          />
        </TabsContent>

        <TabsContent value="timeline" className="pt-4 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-[13px] font-medium uppercase tracking-[0.06em] text-[var(--text-muted)]">
              Project Timeline
            </h2>
            <span className="text-xs font-mono text-[var(--text-muted)]">
              {formatDateKey(project.startDate, df)} → {formatDateKey(project.targetDate, df)}
            </span>
          </div>
          <div className="space-y-1 border-l border-[var(--border-primary)] pl-4">
            {[
              ...project.milestones.map((m) => ({
                id: m.id,
                date: m.targetDate ?? '',
                label: `Milestone: ${m.title}`,
                done: m.completed,
              })),
              ...projectTasks
                .filter((t) => t.dueDate)
                .map((t) => ({
                  id: t.id,
                  date: t.dueDate!,
                  label: `Task: ${t.title}`,
                  done: t.status === 'done',
                })),
            ]
              .sort((a, b) => (a.date || '9999').localeCompare(b.date || '9999'))
              .map((item) => (
                <div key={item.id} className="flex items-center justify-between text-xs py-1.5">
                  <span className={item.done ? 'line-through text-[var(--text-muted)]' : ''}>
                    {item.label}
                  </span>
                  <span className="font-mono text-[var(--text-muted)]">
                    {formatDateKey(item.date, df)}
                  </span>
                </div>
              ))}
          </div>
        </TabsContent>

        <TabsContent value="milestones" className="pt-4 space-y-4">
          <div className="flex flex-wrap gap-2 border-b border-[var(--border-subtle)] pb-3">
            <div className="flex-1 min-w-[200px]">
              <Input
                placeholder="New milestone title…"
                value={newMilestoneTitle}
                onChange={(e) => setNewMilestoneTitle(e.target.value)}
              />
            </div>
            <Input
              type="date"
              value={newMilestoneDate}
              onChange={(e) => setNewMilestoneDate(e.target.value)}
            />
            <Button
              size="sm"
              variant="primary"
              disabled={!newMilestoneTitle.trim()}
              onClick={() => {
                updateProject.mutate({
                  id: project.id,
                  patch: {
                    milestones: [
                      ...project.milestones,
                      {
                        id: generateId(),
                        title: newMilestoneTitle.trim(),
                        targetDate: newMilestoneDate || null,
                        completed: false,
                      },
                    ],
                  },
                });
                setNewMilestoneTitle('');
              }}
            >
              Add Milestone
            </Button>
          </div>
          <ul className="divide-y divide-[var(--border-subtle)]">
            {project.milestones.map((m) => (
              <li
                key={m.id}
                className="flex items-center justify-between px-1 py-2.5 text-xs"
              >
                <Checkbox
                  checked={m.completed}
                  onCheckedChange={(checked) =>
                    updateProject.mutate({
                      id: project.id,
                      patch: {
                        milestones: project.milestones.map((x) =>
                          x.id === m.id ? { ...x, completed: checked } : x,
                        ),
                      },
                    })
                  }
                  label={m.title}
                />
                <span className="font-mono text-[var(--text-muted)]">
                  {formatDateKey(m.targetDate, df)}
                </span>
              </li>
            ))}
          </ul>
        </TabsContent>

        <TabsContent value="docs" className="pt-4 space-y-3">
          <div className="flex justify-end">
            <Button
              size="sm"
              variant="primary"
              onClick={async () => {
                const n = await createNote.mutateAsync({
                  title: `${project.name} — Spec Note`,
                  contentHtml: `<h1>${project.name}</h1><p>Project documentation note.</p>`,
                  plainText: '',
                  parentId: null,
                  sortOrder: snapshot.notes.length,
                  collectionId: null,
                  tagIds: [],
                  linkedNoteIds: [],
                  linkedResourceIds: [],
                  linkedProjectIds: [project.id],
                  linkedTopicIds: [],
                  attachmentIds: [],
                  revisions: [],
                  favorite: false,
                  pinned: false,
                });
                navigate(`/knowledge/notes/${n.id}`);
              }}
            >
              Create Project Note
            </Button>
          </div>
          <div className="divide-y divide-[var(--border-subtle)]">
            {linkedNotes.map((n) => (
              <div key={n.id} className="py-2.5">
                <Link
                  to={`/knowledge/notes/${n.id}`}
                  className="text-sm font-medium text-[var(--accent-primary)] hover:underline"
                >
                  {n.title || 'Untitled note'}
                </Link>
                {n.plainText && (
                  <p className="text-xs text-[var(--text-muted)] mt-0.5 line-clamp-2">{n.plainText}</p>
                )}
              </div>
            ))}
          </div>
        </TabsContent>

        <TabsContent value="resources" className="pt-4 space-y-3">
          <div className="divide-y divide-[var(--border-subtle)]">
            {linkedResources.map((r) => (
              <div key={r.id} className="py-2.5 flex items-center justify-between gap-2">
                <Link
                  to={`/knowledge/vault/${r.id}`}
                  className="text-sm font-medium text-[var(--accent-primary)] hover:underline"
                >
                  {r.title}
                </Link>
                <span className="text-xs text-[var(--text-muted)]">
                  {r.sourcePlatform} · {r.status}
                </span>
              </div>
            ))}
          </div>
        </TabsContent>

        <TabsContent value="experiments" className="pt-4 space-y-4">
          <div className="space-y-2.5 border-b border-[var(--border-subtle)] pb-4">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              <Input
                placeholder="Experiment title…"
                value={expTitle}
                onChange={(e) => setExpTitle(e.target.value)}
              />
              <Input
                placeholder="Hypothesis…"
                value={expHypo}
                onChange={(e) => setExpHypo(e.target.value)}
              />
            </div>
            <Button
              size="sm"
              variant="secondary"
              disabled={!expTitle.trim()}
              onClick={() => {
                updateProject.mutate({
                  id: project.id,
                  patch: {
                    experiments: [
                      {
                        id: generateId(),
                        title: expTitle.trim(),
                        hypothesis: expHypo.trim(),
                        outcome: '',
                        status: 'planned',
                        createdAt: new Date().toISOString(),
                      },
                      ...project.experiments,
                    ],
                  },
                });
                setExpTitle('');
                setExpHypo('');
              }}
            >
              Log Experiment
            </Button>
          </div>
          <div className="divide-y divide-[var(--border-subtle)]">
            {project.experiments.map((exp) => (
              <div key={exp.id} className="py-3 text-xs space-y-1">
                <div className="flex items-center justify-between">
                  <span className="font-medium text-[var(--text-primary)]">{exp.title}</span>
                  <Badge variant="accent">{exp.status}</Badge>
                </div>
                <p className="text-[var(--text-secondary)]">Hypothesis: {exp.hypothesis}</p>
                {exp.outcome && <p className="text-[var(--status-success)]">Outcome: {exp.outcome}</p>}
              </div>
            ))}
          </div>
        </TabsContent>

        <TabsContent value="activity" className="pt-4 space-y-4">
          <div className="space-y-2.5 border-b border-[var(--border-subtle)] pb-4">
            <Input
              placeholder="Development log title…"
              value={logTitle}
              onChange={(e) => setLogTitle(e.target.value)}
            />
            <Textarea
              rows={2}
              placeholder="Engineering notes, blockers resolved, or decisions made…"
              value={logContent}
              onChange={(e) => setLogContent(e.target.value)}
            />
            <Button
              size="sm"
              variant="primary"
              disabled={!logTitle.trim()}
              onClick={() => {
                updateProject.mutate({
                  id: project.id,
                  patch: {
                    logs: [
                      {
                        id: generateId(),
                        timestamp: new Date().toISOString(),
                        title: logTitle.trim(),
                        content: logContent.trim(),
                      },
                      ...project.logs,
                    ],
                  },
                });
                setLogTitle('');
                setLogContent('');
              }}
            >
              Add Dev Log Entry
            </Button>
          </div>
          <div className="divide-y divide-[var(--border-subtle)]">
            {project.logs.map((log) => (
              <div key={log.id} className="py-2.5 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-medium text-[var(--text-primary)]">{log.title}</span>
                  <span className="font-mono text-[11px] text-[var(--text-muted)]">
                    {formatTimestamp(log.timestamp, tz, df)}
                  </span>
                </div>
                <p className="text-[var(--text-secondary)] mt-1">{log.content}</p>
              </div>
            ))}
          </div>
        </TabsContent>
      </Tabs>

      <TaskModal
        open={taskModalOpen}
        onOpenChange={setTaskModalOpen}
        editing={editingTask}
        defaultProjectId={project.id}
      />
    </div>
  );
}
