import { useState } from 'react';
import { Link } from 'react-router-dom';
import { FolderKanban, Plus, Star, Trash2 } from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { Dialog } from '@/components/ui/Dialog';
import { EmptyState } from '@/components/ui/Feedback';
import { Input, NativeSelect, Textarea } from '@/components/ui/Input';
import {
  useWorkspaceMutation,
  useWorkspacePreferences,
  useWorkspaceSnapshot,
} from '@/hooks/useWorkspaceData';
import { workspaceService } from '@/services/mock/mockWorkspaceService';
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
    <div className="space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-[var(--border-subtle)] pb-3">
        <div>
          <h1 className="text-[24px] font-semibold text-[var(--text-primary)] flex items-center gap-2">
            <FolderKanban className="w-5 h-5 text-[var(--accent-primary)]" />
            Projects
          </h1>
          <p className="text-xs text-[var(--text-secondary)]">
            Software, research, academic, and personal workspaces with calculated progress.
          </p>
        </div>

        <Button
          size="sm"
          variant="primary"
          icon={<Plus className="w-3.5 h-3.5" />}
          onClick={() => setModalOpen(true)}
        >
          New Project
        </Button>
      </div>

      <div className="flex flex-wrap gap-1.5">
        {(['all', 'software', 'research', 'academic', 'personal'] as const).map((cat) => (
          <button
            key={cat}
            type="button"
            onClick={() => setCategoryFilter(cat)}
            className={`rounded-[6px] border px-2.5 py-1 text-xs font-medium capitalize cursor-pointer ${
              categoryFilter === cat
                ? 'bg-[var(--accent-soft)] border-[var(--accent-border)] text-[var(--accent-primary)]'
                : 'bg-[var(--bg-surface)] border-[var(--border-primary)] text-[var(--text-secondary)]'
            }`}
          >
            {cat}
          </button>
        ))}
      </div>

      {projects.length === 0 ? (
        <EmptyState
          icon={<FolderKanban className="w-5 h-5" />}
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
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
          {projects.map((p) => {
            const prog = calculateProjectProgress(p, snapshot.tasks);
            return (
              <Card key={p.id} className="flex flex-col justify-between gap-3">
                <div className="space-y-2">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="flex items-center gap-1.5 flex-wrap">
                        <Badge variant="accent">{p.category}</Badge>
                        <Badge>{p.status}</Badge>
                      </div>
                      <Link
                        to={`/execution/projects/${p.id}`}
                        className="mt-1.5 block text-[16px] font-semibold text-[var(--text-primary)] hover:text-[var(--accent-primary)]"
                      >
                        {p.name}
                      </Link>
                    </div>
                    <div className="flex items-center gap-1">
                      <button
                        type="button"
                        aria-label={`Favorite ${p.name}`}
                        onClick={() =>
                          updateProject.mutate({ id: p.id, patch: { favorite: !p.favorite } })
                        }
                        className="p-1 cursor-pointer"
                      >
                        <Star
                          className={`w-4 h-4 ${
                            p.favorite
                              ? 'fill-[var(--status-warning)] text-[var(--status-warning)]'
                              : 'text-[var(--text-muted)]'
                          }`}
                        />
                      </button>
                      <Button
                        size="xs"
                        variant="ghost"
                        aria-label={`Delete ${p.name}`}
                        icon={<Trash2 className="w-3.5 h-3.5 text-[var(--status-error)]" />}
                        onClick={async () => {
                          await deleteProject.mutateAsync(p.id);
                          pushToast({
                            title: `Moved "${p.name}" to Trash`,
                            variant: 'info',
                            actionLabel: 'Undo',
                            onAction: () => restoreProject.mutate(p.id),
                          });
                        }}
                      />
                    </div>
                  </div>
                  <p className="text-xs text-[var(--text-secondary)]">
                    {p.objective || p.description}
                  </p>
                </div>

                <div className="space-y-1.5 pt-2 border-t border-[var(--border-subtle)]">
                  <div className="flex items-center justify-between text-xs">
                    <span className="text-[var(--text-muted)]">{prog.explanation}</span>
                    <span className="font-mono font-semibold text-[var(--text-primary)]">
                      {prog.percentage}%
                    </span>
                  </div>
                  <div className="h-1.5 w-full rounded-full bg-[var(--bg-elevated)] overflow-hidden">
                    <div
                      className="h-full bg-[var(--accent-primary)] transition-all"
                      style={{ width: `${prog.percentage}%` }}
                    />
                  </div>
                  <div className="flex items-center justify-between text-[11px] text-[var(--text-muted)]">
                    <span>Target: {formatDateKey(p.targetDate, df)}</span>
                    <Link
                      to={`/execution/projects/${p.id}`}
                      className="text-[var(--accent-primary)] font-medium hover:underline"
                    >
                      Open Workspace →
                    </Link>
                  </div>
                </div>
              </Card>
            );
          })}
        </div>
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
