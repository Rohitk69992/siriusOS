import { useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { ArrowLeft, Plus } from 'lucide-react';
import { BacklinksPanel } from '@/components/shared/BacklinksPanel';
import { PriorityBadge, TaskStatusBadge } from '@/components/shared/StatusBadge';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { Input, NativeSelect, Textarea } from '@/components/ui/Input';
import { Checkbox, Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/Primitives';
import { TaskKanbanBoard } from '@/features/tasks/TaskKanbanBoard';
import { TaskModal } from '@/features/tasks/TaskModal';
import {
  useWorkspaceMutation,
  useWorkspacePreferences,
  useWorkspaceSnapshot,
} from '@/hooks/useWorkspaceData';
import { workspaceService } from '@/services/mock/mockWorkspaceService';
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
      <Card className="space-y-3">
        <h1 className="text-lg font-semibold">Project not found</h1>
        <Button size="sm" variant="secondary" onClick={() => navigate('/execution/projects')}>
          Back to Projects
        </Button>
      </Card>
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
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border-subtle)] pb-3">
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
      </div>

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

        <TabsContent value="overview" className="pt-4 space-y-4">
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
            <Card className="lg:col-span-2 space-y-3">
              <h2 className="text-sm font-semibold">Objective &amp; Scope</h2>
              <p className="text-xs text-[var(--text-primary)]">{project.objective || '—'}</p>
              <p className="text-xs text-[var(--text-secondary)]">{project.description}</p>

              <div className="border-t border-[var(--border-subtle)] pt-3 space-y-2">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-medium text-[var(--text-primary)]">
                    Calculated Progress: {prog.percentage}%
                  </span>
                  <span className="text-[var(--text-muted)]">{prog.explanation}</span>
                </div>
                <div className="h-2 rounded-full bg-[var(--bg-elevated)] overflow-hidden">
                  <div
                    className="h-full bg-[var(--accent-primary)]"
                    style={{ width: `${prog.percentage}%` }}
                  />
                </div>
                <div className="flex flex-wrap items-center gap-2 pt-1">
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
            </Card>

            <Card>
              <BacklinksPanel entityType="project" entityId={project.id} />
            </Card>
          </div>
        </TabsContent>

        <TabsContent value="tasks" className="pt-4">
          <Card padding="none">
            {projectTasks.length === 0 ? (
              <div className="p-6 text-xs text-[var(--text-muted)] text-center">
                No tasks linked to this project yet.
              </div>
            ) : (
              <ul className="divide-y divide-[var(--border-subtle)]">
                {projectTasks.map((t) => (
                  <li key={t.id} className="flex items-center justify-between gap-3 px-4 py-2.5 text-xs">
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
            )}
          </Card>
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

        <TabsContent value="timeline" className="pt-4">
          <Card className="space-y-3">
            <h2 className="text-sm font-semibold">Project Timeline</h2>
            <div className="text-xs text-[var(--text-muted)]">
              Start: {formatDateKey(project.startDate, df)} → Target:{' '}
              {formatDateKey(project.targetDate, df)}
            </div>
            <div className="space-y-2 border-l-2 border-[var(--border-primary)] pl-4">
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
                  <div key={item.id} className="flex items-center justify-between text-xs py-1">
                    <span className={item.done ? 'line-through text-[var(--text-muted)]' : ''}>
                      {item.label}
                    </span>
                    <span className="font-mono text-[var(--text-muted)]">
                      {formatDateKey(item.date, df)}
                    </span>
                  </div>
                ))}
            </div>
          </Card>
        </TabsContent>

        <TabsContent value="milestones" className="pt-4 space-y-3">
          <Card className="space-y-3">
            <div className="flex flex-wrap gap-2">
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
            <ul className="space-y-2">
              {project.milestones.map((m) => (
                <li
                  key={m.id}
                  className="flex items-center justify-between rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-3 py-2 text-xs"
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
          </Card>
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
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            {linkedNotes.map((n) => (
              <Card key={n.id} padding="sm">
                <Link
                  to={`/knowledge/notes/${n.id}`}
                  className="text-sm font-medium text-[var(--accent-primary)] hover:underline"
                >
                  {n.title || 'Untitled note'}
                </Link>
                <p className="text-xs text-[var(--text-muted)] mt-1 line-clamp-2">{n.plainText}</p>
              </Card>
            ))}
          </div>
        </TabsContent>

        <TabsContent value="resources" className="pt-4 space-y-3">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            {linkedResources.map((r) => (
              <Card key={r.id} padding="sm">
                <Link
                  to={`/knowledge/vault/${r.id}`}
                  className="text-sm font-medium text-[var(--accent-primary)] hover:underline"
                >
                  {r.title}
                </Link>
                <div className="text-xs text-[var(--text-muted)] mt-0.5">
                  {r.sourcePlatform} · {r.status}
                </div>
              </Card>
            ))}
          </div>
        </TabsContent>

        <TabsContent value="experiments" className="pt-4 space-y-3">
          <Card className="space-y-3">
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
            {project.experiments.map((exp) => (
              <div
                key={exp.id}
                className="rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] p-3 text-xs space-y-1"
              >
                <div className="flex items-center justify-between">
                  <span className="font-semibold">{exp.title}</span>
                  <Badge variant="accent">{exp.status}</Badge>
                </div>
                <p className="text-[var(--text-secondary)]">Hypothesis: {exp.hypothesis}</p>
                {exp.outcome && <p className="text-[var(--status-success)]">Outcome: {exp.outcome}</p>}
              </div>
            ))}
          </Card>
        </TabsContent>

        <TabsContent value="activity" className="pt-4 space-y-3">
          <Card className="space-y-3">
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
            <div className="space-y-2 pt-2">
              {project.logs.map((log) => (
                <div
                  key={log.id}
                  className="rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] p-2.5 text-xs"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-medium">{log.title}</span>
                    <span className="font-mono text-[11px] text-[var(--text-muted)]">
                      {formatTimestamp(log.timestamp, tz, df)}
                    </span>
                  </div>
                  <p className="text-[var(--text-secondary)] mt-1">{log.content}</p>
                </div>
              ))}
            </div>
          </Card>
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
