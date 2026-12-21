import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Plus, Star, Trash2 } from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Dialog } from '@/components/ui/Dialog';
import { Input, NativeSelect, Textarea } from '@/components/ui/Input';
import { SpatialSurface } from '@/components/ui/SpatialSurface';
import {
  ContextualActions,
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
import { useUIStore } from '@/stores/useUIStore';
import type { ProjectCategory, ProjectStatus } from '@/types/domain';
import { formatDateKey, getTodayDateKey } from '@/utils/dates';
import { calculateProjectProgress } from '@/utils/progress';

export function ProjectsPage() {
  const { data: snapshot } = useWorkspaceSnapshot();
  const { data: prefs } = useWorkspacePreferences();
  const pushToast = useUIStore((s) => s.pushToast);

  const [categoryFilter, setCategoryFilter] = useState<ProjectCategory | 'all'>('all');
  const [modalOpen, setModalOpen] = useState(false);
  const [name, setName] = useState('');
  const [category, setCategory] = useState<ProjectCategory>('software');
  const [status, setStatus] = useState<ProjectStatus>('active');
  const [objective, setObjective] = useState('');
  const [description, setDescription] = useState('');
  const [targetDate, setTargetDate] = useState('');
  const [error, setError] = useState<string | null>(null);

  const createProject = useWorkspaceMutation((p: Parameters<typeof workspaceService.createProject>[0]) =>
    workspaceService.createProject(p),
  );
  const updateProject = useWorkspaceMutation(
    ({ id, patch }: { id: string; patch: Parameters<typeof workspaceService.updateProject>[1] }) =>
      workspaceService.updateProject(id, patch),
  );
  const deleteProject = useWorkspaceMutation((id: string) =>
    workspaceService.softDeleteProject(id),
  );
  const restoreProject = useWorkspaceMutation((id: string) =>
    workspaceService.restoreEntity('project', id),
  );

  if (!snapshot) return null;

  const df = prefs?.dateFormat ?? 'DD MMM YYYY';
  const projects = snapshot.projects.filter(
    (p) => !p.deletedAt && (categoryFilter === 'all' || p.category === categoryFilter),
  );

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) {
      setError('Project name is required.');
      return;
    }
    await createProject.mutateAsync({
      name: name.trim(),
      category,
      description: description.trim(),
      objective: objective.trim(),
      status,
      startDate: getTodayDateKey(prefs?.timezone),
      targetDate: targetDate || null,
      progressMode: 'tasks',
      milestones: [],
      resourceIds: [],
      noteIds: [],
      attachmentIds: [],
      logs: [],
      experiments: [],
      favorite: false,
      pinned: false,
    });
    setName('');
    setObjective('');
    setDescription('');
    setModalOpen(false);
    pushToast({ title: 'Project created', variant: 'success' });
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Projects"
        actions={
          <Button
            size="sm"
            variant="primary"
            icon={<Plus className="w-3.5 h-3.5" />}
            onClick={() => setModalOpen(true)}
          >
            New Project
          </Button>
        }
      />

      <SpatialSurface level="panel" className="p-2 flex flex-wrap gap-1.5">
        {(['all', 'software', 'research', 'academic', 'personal'] as const).map((cat) => (
          <button
            key={cat}
            type="button"
            onClick={() => setCategoryFilter(cat)}
            className={`rounded-[var(--radius-md)] px-3 py-1.5 text-xs font-medium capitalize cursor-pointer transition-all ${
              categoryFilter === cat
                ? 'bg-[var(--bg-active)] text-[var(--text-primary)] shadow-[var(--shadow-sm)] border border-[var(--border-focus)]/40'
                : 'text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] border border-transparent'
            }`}
          >
            {cat}
          </button>
        ))}
      </SpatialSurface>

      {projects.length === 0 ? (
        <SpatialSurface level="workspace" className="p-6">
          <MinimalEmptyState
            title="You haven't created any projects."
            description="Create a software, research, academic, or personal project workspace to track tasks, milestones, notes, and resources."
            action={
              <Button
                size="sm"
                variant="primary"
                icon={<Plus className="w-3.5 h-3.5" />}
                onClick={() => setModalOpen(true)}
              >
                New project
              </Button>
            }
          />
        </SpatialSurface>
      ) : (
        <SpatialSurface level="workspace">
          <div className="divide-y divide-[var(--border-subtle)] px-4">
          {projects.map((p) => {
            const prog = calculateProjectProgress(p, snapshot.tasks);
            return (
              <ItemRow
                key={p.id}
                actions={
                  <div className="flex items-center gap-2 shrink-0">
                    <div className="hidden sm:flex items-center gap-2 w-32">
                      <div className="h-[4px] flex-1 rounded-full bg-[var(--bg-surface)] overflow-hidden">
                        <div
                          className="h-full bg-gradient-to-r from-[var(--accent-primary)] to-[var(--accent-cyan)] transition-all"
                          style={{ width: `${prog.percentage}%` }}
                        />
                      </div>
                      <span className="font-mono text-[11px] tabular-nums text-[var(--text-muted)] w-8 text-right">
                        {prog.percentage}%
                      </span>
                    </div>
                    <button
                      type="button"
                      aria-label={`Favorite ${p.name}`}
                      onClick={() =>
                        updateProject.mutate({ id: p.id, patch: { favorite: !p.favorite } })
                      }
                      className="p-1 rounded hover:bg-[var(--bg-hover)] cursor-pointer"
                    >
                      <Star
                        className={`w-3.5 h-3.5 ${
                          p.favorite
                            ? 'fill-[var(--status-warning)] text-[var(--status-warning)]'
                            : 'text-[var(--text-muted)]'
                        }`}
                      />
                    </button>
                    <ContextualActions
                      primary={
                        <Link
                          to={`/execution/projects/${p.id}`}
                          className="text-xs font-medium text-[var(--accent-primary)] hover:underline px-1.5"
                        >
                          Open
                        </Link>
                      }
                      menuLabel={`Actions for ${p.name}`}
                      overflow={[
                        {
                          label: 'Move to Trash',
                          danger: true,
                          icon: <Trash2 className="w-3.5 h-3.5" />,
                          onSelect: () => {
                            void (async () => {
                              await deleteProject.mutateAsync(p.id);
                              pushToast({
                                title: `Moved "${p.name}" to Trash`,
                                variant: 'info',
                                actionLabel: 'Undo',
                                onAction: () => restoreProject.mutate(p.id),
                              });
                            })();
                          },
                        },
                      ]}
                    />
                  </div>
                }
              >
                <div className="min-w-0 space-y-1">
                  <div className="flex items-center gap-2 flex-wrap">
                    <Link
                      to={`/execution/projects/${p.id}`}
                      className="text-[14.5px] font-medium text-[var(--text-primary)] hover:text-[var(--accent-primary)] truncate"
                    >
                      {p.name}
                    </Link>
                    <span className="text-[11px] text-[var(--text-muted)] capitalize">
                      {p.category}
                    </span>
                    <Badge>{p.status}</Badge>
                  </div>
                  {(p.objective || p.description) && (
                    <p className="text-xs text-[var(--text-secondary)] truncate">
                      {p.objective || p.description}
                    </p>
                  )}
                  <div className="flex flex-wrap items-center gap-3 text-[11px] text-[var(--text-muted)]">
                    <span>{prog.explanation}</span>
                    {p.targetDate && (
                      <span className="font-mono">Target {formatDateKey(p.targetDate, df)}</span>
                    )}
                  </div>
                </div>
              </ItemRow>
            );
          })}
          </div>
        </SpatialSurface>
      )}

      <Dialog open={modalOpen} onOpenChange={setModalOpen} title="Create Project" maxWidth="md">
        <form onSubmit={handleCreate} className="space-y-3">
          <Input
            label="Project Name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            error={error ?? undefined}
            autoFocus
          />
          <div className="grid grid-cols-2 gap-2.5">
            <NativeSelect
              label="Category"
              value={category}
              onChange={(e) => setCategory(e.target.value as ProjectCategory)}
            >
              <option value="software">Software</option>
              <option value="research">Research</option>
              <option value="academic">Academic</option>
              <option value="personal">Personal</option>
            </NativeSelect>
            <NativeSelect
              label="Status"
              value={status}
              onChange={(e) => setStatus(e.target.value as ProjectStatus)}
            >
              <option value="planning">Planning</option>
              <option value="active">Active</option>
              <option value="on_hold">On Hold</option>
              <option value="completed">Completed</option>
            </NativeSelect>
          </div>
          <Input
            label="Objective"
            value={objective}
            onChange={(e) => setObjective(e.target.value)}
            placeholder="Primary measurable outcome..."
          />
          <Textarea
            label="Description"
            rows={2}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />
          <Input
            label="Target Date"
            type="date"
            value={targetDate}
            onChange={(e) => setTargetDate(e.target.value)}
          />
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="ghost" onClick={() => setModalOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary">
              Create Project
            </Button>
          </div>
        </form>
      </Dialog>
    </div>
  );
}
