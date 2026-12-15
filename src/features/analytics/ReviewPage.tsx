import { useEffect, useState } from 'react';
import { Save } from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Textarea } from '@/components/ui/Input';
import { SpatialSurface } from '@/components/ui/SpatialSurface';
import {
  ContentSection,
  PageHeader,
} from '@/components/ui/WorkspacePrimitives';
import {
  useUpdatePreferences,
  useWorkspacePreferences,
  useWorkspaceSnapshot,
} from '@/hooks/useWorkspaceData';
import { useUIStore } from '@/stores/useUIStore';
import { addDaysToDateKey, getTodayDateKey } from '@/utils/dates';

export function ReviewPage({ period }: { period: 'weekly' | 'monthly' }) {
  const { data: snapshot } = useWorkspaceSnapshot();
  const { data: prefs } = useWorkspacePreferences();
  const updatePrefs = useUpdatePreferences();
  const pushToast = useUIStore((s) => s.pushToast);

  const tz = prefs?.timezone ?? 'Asia/Kolkata';
  const todayKey = getTodayDateKey(tz);
  const periodKey =
    period === 'weekly' ? `${todayKey.slice(0, 7)}-W` : todayKey.slice(0, 7);
  const lookbackStart = addDaysToDateKey(todayKey, period === 'weekly' ? -7 : -30);

  const savedEntry = prefs?.reviewReflections?.[periodKey];
  const [observations, setObservations] = useState('');
  const [nextPriorities, setNextPriorities] = useState('');

  useEffect(() => {
    setObservations(savedEntry?.observations ?? '');
    setNextPriorities(savedEntry?.nextPriorities ?? '');
  }, [savedEntry?.observations, savedEntry?.nextPriorities, periodKey]);

  if (!snapshot) return null;

  const activeTasks = snapshot.tasks.filter((t) => !t.deletedAt);
  const completedTasks = activeTasks.filter(
    (t) => t.status === 'done' && (t.completedAt?.slice(0, 10) ?? '') >= lookbackStart,
  );
  const outstandingTasks = activeTasks.filter((t) => t.status !== 'done');
  const recentSessions = snapshot.learningSessions.filter(
    (s) => s.startTime.slice(0, 10) >= lookbackStart,
  );
  const completedMilestones = snapshot.projects
    .filter((p) => !p.deletedAt)
    .flatMap((p) =>
      p.milestones
        .filter((m) => m.completed)
        .map((m) => ({ project: p.name, milestone: m.title })),
    );

  const handleSave = () => {
    if (!prefs) return;
    updatePrefs.mutate({
      reviewReflections: {
        ...prefs.reviewReflections,
        [periodKey]: {
          periodKey,
          periodType: period,
          observations,
          nextPriorities,
          updatedAt: new Date().toISOString(),
        },
      },
    });
    pushToast({ title: `Saved ${period} review reflection`, variant: 'success' });
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title={period === 'weekly' ? 'Weekly Review' : 'Monthly Review'}
        actions={
          <div className="flex items-center gap-3">
            <span className="hidden sm:inline font-mono text-xs text-[var(--text-muted)]">
              Since {lookbackStart}
            </span>
            <Button
              size="sm"
              variant="primary"
              icon={<Save className="w-3.5 h-3.5" />}
              onClick={handleSave}
            >
              Save Reflection
            </Button>
          </div>
        }
      />

      <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
        <SpatialSurface level="workspace" className="p-4">
          <ContentSection title="Completed Objectives" count={completedTasks.length}>
            {completedTasks.length === 0 ? (
              <p className="text-xs text-[var(--text-muted)]">No completed tasks in this window.</p>
            ) : (
              <ul className="divide-y divide-[var(--border-subtle)] text-xs">
                {completedTasks.map((t) => (
                  <li key={t.id} className="py-2 text-[var(--status-success)]">
                    ✓ {t.title}
                  </li>
                ))}
              </ul>
            )}
          </ContentSection>
        </SpatialSurface>

        <SpatialSurface level="workspace" className="p-4">
          <ContentSection title="Outstanding Work" count={outstandingTasks.length}>
            {outstandingTasks.length === 0 ? (
              <p className="text-xs text-[var(--text-muted)]">No outstanding tasks.</p>
            ) : (
              <ul className="divide-y divide-[var(--border-subtle)] text-xs max-h-48 overflow-y-auto">
                {outstandingTasks.map((t) => (
                  <li key={t.id} className="flex items-center justify-between gap-2 py-2">
                    <span className="truncate text-[var(--text-primary)]">{t.title}</span>
                    <Badge>{t.priority}</Badge>
                  </li>
                ))}
              </ul>
            )}
          </ContentSection>
        </SpatialSurface>

        <SpatialSurface level="workspace" className="p-4">
          <ContentSection title="Learning Achievements" count={recentSessions.length}>
            {recentSessions.length === 0 ? (
              <p className="text-xs text-[var(--text-muted)]">No learning sessions logged in this window.</p>
            ) : (
              <ul className="divide-y divide-[var(--border-subtle)] text-xs">
                {recentSessions.map((s) => (
                  <li key={s.id} className="py-2">
                    <span className="font-medium text-[var(--text-primary)]">{s.objective}</span>{' '}
                    <span className="font-mono tabular-nums text-[var(--text-muted)]">({s.durationMinutes}m)</span>
                  </li>
                ))}
              </ul>
            )}
          </ContentSection>
        </SpatialSurface>

        <SpatialSurface level="workspace" className="p-4">
          <ContentSection title="Project Milestones Completed" count={completedMilestones.length}>
            {completedMilestones.length === 0 ? (
              <p className="text-xs text-[var(--text-muted)]">No completed milestones yet.</p>
            ) : (
              <ul className="divide-y divide-[var(--border-subtle)] text-xs">
                {completedMilestones.map((m, idx) => (
                  <li key={idx} className="py-2">
                    <span className="font-medium text-[var(--text-primary)]">{m.project}:</span> {m.milestone}
                  </li>
                ))}
              </ul>
            )}
          </ContentSection>
        </SpatialSurface>
      </div>

      <SpatialSurface level="panel" className="p-5 space-y-4">
        <Textarea
          label="Personal Observations & Lessons Learned"
          rows={4}
          value={observations}
          onChange={(e) => setObservations(e.target.value)}
          placeholder="What worked well? Where did friction or context switching occur?"
        />
        <Textarea
          label={`Priorities for Next ${period === 'weekly' ? 'Week' : 'Month'}`}
          rows={3}
          value={nextPriorities}
          onChange={(e) => setNextPriorities(e.target.value)}
          placeholder="List top 3 outcomes for the upcoming period..."
        />
      </SpatialSurface>
    </div>
  );
}
