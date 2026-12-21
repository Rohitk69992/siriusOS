import { useState } from 'react';
import { Plus, Trash2 } from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Dialog } from '@/components/ui/Dialog';
import { Input, NativeSelect, Textarea } from '@/components/ui/Input';
import { Checkbox } from '@/components/ui/Primitives';
import { SpatialSurface } from '@/components/ui/SpatialSurface';
import {
  ContextualActions,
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
import type { Goal, GoalHorizon, GoalStatus } from '@/types/domain';
import { formatDateKey } from '@/utils/dates';
import { calculateGoalProgress } from '@/utils/progress';

const HORIZON_LABEL: Record<GoalHorizon, string> = {
  long_term: 'Long-Term',
  yearly: 'Yearly',
  quarterly: 'Quarterly',
  monthly: 'Monthly',
  weekly: 'Weekly',
};

export function GoalsPage() {
  const { data: snapshot } = useWorkspaceSnapshot();
  const { data: prefs } = useWorkspacePreferences();
  const pushToast = useUIStore((s) => s.pushToast);

  const [viewMode, setViewMode] = useState<'list' | 'milestones' | 'roadmap'>('list');
  const [showArchived, setShowArchived] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [horizon, setHorizon] = useState<GoalHorizon>('quarterly');
  const [parentGoalId, setParentGoalId] = useState('');
  const [targetDate, setTargetDate] = useState('');
  const [selectedProjectIds, setSelectedProjectIds] = useState<string[]>([]);

  const createGoal = useWorkspaceMutation((p: Parameters<typeof workspaceService.createGoal>[0]) =>
    workspaceService.createGoal(p),
  );
  const updateGoal = useWorkspaceMutation(
    ({ id, patch }: { id: string; patch: Partial<Goal> }) => workspaceService.updateGoal(id, patch),
  );
  const deleteGoal = useWorkspaceMutation((id: string) => workspaceService.softDeleteGoal(id));

  if (!snapshot) return null;

  const df = prefs?.dateFormat ?? 'DD MMM YYYY';
  const goals = snapshot.goals.filter(
    (g) => !g.deletedAt && (showArchived ? true : g.status !== 'archived'),
  );
  const projects = snapshot.projects.filter((p) => !p.deletedAt);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return;
    await createGoal.mutateAsync({
      title: title.trim(),
      description: description.trim(),
      horizon,
      status: 'in_progress',
      parentGoalId: parentGoalId || null,
      targetDate: targetDate || null,
      progressMode: 'tasks',
      milestones: [],
      projectIds: selectedProjectIds,
      trackIds: [],
    });
    setTitle('');
    setDescription('');
    setSelectedProjectIds([]);
    setModalOpen(false);
    pushToast({ title: 'Goal created', variant: 'success' });
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Goals"
        actions={
          <div className="flex items-center gap-2">
            <Button
              size="xs"
              variant={showArchived ? 'secondary' : 'ghost'}
              onClick={() => setShowArchived((v) => !v)}
            >
              {showArchived ? 'Hide Archived' : 'Show Archived'}
            </Button>
            <Button
              size="sm"
              variant="primary"
              icon={<Plus className="w-3.5 h-3.5" />}
              onClick={() => setModalOpen(true)}
            >
              New Goal
            </Button>
          </div>
        }
      />

      <SpatialSurface level="panel" className="p-2 flex flex-wrap gap-1.5 w-fit">
        {(['list', 'milestones', 'roadmap'] as const).map((m) => (
          <button
            key={m}
            type="button"
            onClick={() => setViewMode(m)}
            className={`rounded-[var(--radius-md)] px-3 py-1.5 text-xs font-medium capitalize cursor-pointer transition-all ${
              viewMode === m
                ? 'bg-[var(--bg-active)] text-[var(--text-primary)] shadow-[var(--shadow-sm)] border border-[var(--border-focus)]/40'
                : 'text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] border border-transparent'
            }`}
          >
            {m}
          </button>
        ))}
      </SpatialSurface>

      {goals.length === 0 ? (
        <SpatialSurface level="workspace" className="p-6">
          <MinimalEmptyState
            title="No goals created yet."
            description="Set long-term, yearly, quarterly, monthly, or weekly goals linked to your projects and tasks."
            action={
              <Button
                size="sm"
                variant="primary"
                icon={<Plus className="w-3.5 h-3.5" />}
                onClick={() => setModalOpen(true)}
              >
                Create goal
              </Button>
            }
          />
        </SpatialSurface>
      ) : viewMode === 'roadmap' ? (
        <div className="grid grid-cols-1 md:grid-cols-5 gap-4 pt-1">
          {(['long_term', 'yearly', 'quarterly', 'monthly', 'weekly'] as GoalHorizon[]).map(
            (h) => {
              const bucket = goals.filter((g) => g.horizon === h);
              return (
                <SpatialSurface key={h} level="panel" className="p-4 space-y-3">
                  <div className="text-[11px] font-medium uppercase tracking-[0.06em] text-[var(--text-muted)] flex items-center justify-between border-b border-[var(--border-subtle)] pb-2">
                    <span>{HORIZON_LABEL[h]}</span>
                    <span className="font-mono tabular-nums">{bucket.length}</span>
                  </div>
                  <div className="divide-y divide-[var(--border-subtle)]">
                    {bucket.map((g) => {
                      const prog = calculateGoalProgress(g, snapshot.tasks, snapshot.projects);
                      return (
                        <div key={g.id} className="py-2.5 text-xs space-y-1">
                          <div className="font-medium text-[var(--text-primary)]">{g.title}</div>
                          <div className="font-mono text-[11px] tabular-nums text-[var(--accent-starlight)]">
                            {prog.percentage}% · {g.status.replace('_', ' ')}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </SpatialSurface>
              );
            },
          )}
        </div>
      ) : viewMode === 'milestones' ? (
        <div className="space-y-3">
          {goals.map((g) => (
            <SpatialSurface key={g.id} level="workspace" className="p-4 space-y-2.5">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-medium text-[var(--text-primary)]">{g.title}</h2>
                <Badge variant="accent">{HORIZON_LABEL[g.horizon]}</Badge>
              </div>
              {g.milestones.length === 0 ? (
                <p className="text-xs text-[var(--text-muted)]">No milestones attached.</p>
              ) : (
                <ul className="space-y-1.5">
                  {g.milestones.map((m) => (
                    <li key={m.id}>
                      <Checkbox
                        checked={m.completed}
                        onCheckedChange={(checked) =>
                          updateGoal.mutate({
                            id: g.id,
                            patch: {
                              milestones: g.milestones.map((x) =>
                                x.id === m.id ? { ...x, completed: checked } : x,
                              ),
                            },
                          })
                        }
                        label={m.title}
                      />
                    </li>
                  ))}
                </ul>
              )}
            </SpatialSurface>
          ))}
        </div>
      ) : (
        <div className="space-y-3">
          {goals.map((g) => {
            const prog = calculateGoalProgress(g, snapshot.tasks, snapshot.projects);
            const parent = g.parentGoalId ? goals.find((p) => p.id === g.parentGoalId) : undefined;
            return (
              <SpatialSurface key={g.id} level="workspace" className="p-4 group space-y-3">
                <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="text-[11px] font-medium uppercase tracking-[0.06em] text-[var(--accent-primary)]">
                        {HORIZON_LABEL[g.horizon]}
                      </span>
                      {parent && (
                        <span className="text-[11px] text-[var(--text-muted)]">
                          · Under {parent.title}
                        </span>
                      )}
                      {g.targetDate && (
                        <span className="font-mono text-[11px] text-[var(--text-muted)]">
                          · Target {formatDateKey(g.targetDate, df)}
                        </span>
                      )}
                    </div>
                    <h2 className="text-[15px] font-medium text-[var(--text-primary)] mt-1">
                      {g.title}
                    </h2>
                    {g.description && (
                      <p className="text-xs text-[var(--text-secondary)] mt-0.5">{g.description}</p>
                    )}
                  </div>

                  <div className="flex items-center gap-2 shrink-0">
                    <NativeSelect
                      aria-label={`Status for ${g.title}`}
                      value={g.status}
                      onChange={(e) =>
                        updateGoal.mutate({
                          id: g.id,
                          patch: { status: e.target.value as GoalStatus },
                        })
                      }
                    >
                      <option value="not_started">Not Started</option>
                      <option value="in_progress">In Progress</option>
                      <option value="at_risk">At Risk</option>
                      <option value="completed">Completed</option>
                      <option value="archived">Archived</option>
                    </NativeSelect>
                    <ContextualActions
                      menuLabel={`Actions for ${g.title}`}
                      overflow={[
                        {
                          label: 'Move to Trash',
                          danger: true,
                          icon: <Trash2 className="w-3.5 h-3.5" />,
                          onSelect: () => deleteGoal.mutate(g.id),
                        },
                      ]}
                    />
                  </div>
                </div>

                <div className="space-y-1.5">
                  <div className="flex items-center justify-between text-xs">
                    <span className="text-[var(--text-muted)]">{prog.explanation}</span>
                    <span className="font-mono font-medium tabular-nums text-[var(--text-primary)]">
                      {prog.percentage}%
                    </span>
                  </div>
                  <div className="h-1.5 rounded-full bg-[var(--bg-surface)] overflow-hidden">
                    <div
                      className="h-full bg-gradient-to-r from-[var(--accent-primary)] to-[var(--accent-cyan)] transition-all"
                      style={{ width: `${prog.percentage}%` }}
                    />
                  </div>
                </div>
              </SpatialSurface>
            );
          })}
        </div>
      )}

      <Dialog open={modalOpen} onOpenChange={setModalOpen} title="Create Goal" maxWidth="md">
        <form onSubmit={handleCreate} className="space-y-3">
          <Input
            label="Goal Title"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            required
            autoFocus
          />
          <Textarea
            label="Description"
            rows={2}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />
          <div className="grid grid-cols-2 gap-2.5">
            <NativeSelect
              label="Horizon"
              value={horizon}
              onChange={(e) => setHorizon(e.target.value as GoalHorizon)}
            >
              <option value="long_term">Long-Term</option>
              <option value="yearly">Yearly</option>
              <option value="quarterly">Quarterly</option>
              <option value="monthly">Monthly</option>
              <option value="weekly">Weekly</option>
            </NativeSelect>
            <Input
              label="Target Date"
              type="date"
              value={targetDate}
              onChange={(e) => setTargetDate(e.target.value)}
            />
          </div>
          <NativeSelect
            label="Parent Goal"
            value={parentGoalId}
            onChange={(e) => setParentGoalId(e.target.value)}
          >
            <option value="">None (Top-level)</option>
            {goals.map((g) => (
              <option key={g.id} value={g.id}>
                {g.title}
              </option>
            ))}
          </NativeSelect>
          {projects.length > 0 && (
            <div className="space-y-1">
              <span className="text-xs font-medium text-[var(--text-secondary)]">
                Link Projects
              </span>
              <div className="flex flex-wrap gap-1.5">
                {projects.map((p) => {
                  const active = selectedProjectIds.includes(p.id);
                  return (
                    <button
                      key={p.id}
                      type="button"
                      onClick={() =>
                        setSelectedProjectIds((prev) =>
                          active ? prev.filter((id) => id !== p.id) : [...prev, p.id],
                        )
                      }
                      className={`rounded px-2 py-1 text-xs border cursor-pointer ${
                        active
                          ? 'bg-[var(--accent-soft)] border-[var(--accent-border)] text-[var(--accent-primary)]'
                          : 'border-[var(--border-primary)] text-[var(--text-secondary)]'
                      }`}
                    >
                      {p.name}
                    </button>
                  );
                })}
              </div>
            </div>
          )}
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="ghost" onClick={() => setModalOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary">
              Create Goal
            </Button>
          </div>
        </form>
      </Dialog>
    </div>
  );
}
