import { useEffect, useState } from 'react';
import { BookOpen, Compass, Save } from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { Textarea } from '@/components/ui/Input';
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
    <div className="space-y-5">
      <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-3">
        <div>
          <h1 className="text-[24px] font-semibold text-[var(--text-primary)] flex items-center gap-2">
            {period === 'weekly' ? (
              <Compass className="w-5 h-5 text-[var(--accent-primary)]" />
            ) : (
              <BookOpen className="w-5 h-5 text-[var(--accent-primary)]" />
            )}
            {period === 'weekly' ? 'Weekly Review' : 'Monthly Review'}
          </h1>
          <p className="text-xs text-[var(--text-secondary)]">
            Period window since <span className="font-mono">{lookbackStart}</span> · Reflect on execution, learning, and next priorities.
          </p>
        </div>
        <Button
          size="sm"
          variant="primary"
          icon={<Save className="w-3.5 h-3.5" />}
          onClick={handleSave}
        >
          Save Reflection
        </Button>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <Card className="space-y-2">
          <h2 className="text-sm font-semibold">
            Completed Objectives ({completedTasks.length})
          </h2>
          {completedTasks.length === 0 ? (
            <p className="text-xs text-[var(--text-muted)]">No completed tasks in this window.</p>
          ) : (
            <ul className="space-y-1 text-xs">
              {completedTasks.map((t) => (
                <li key={t.id} className="text-[var(--status-success)]">
                  ✓ {t.title}
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card className="space-y-2">
          <h2 className="text-sm font-semibold">
            Outstanding Work ({outstandingTasks.length})
          </h2>
          {outstandingTasks.length === 0 ? (
            <p className="text-xs text-[var(--text-muted)]">No outstanding tasks.</p>
          ) : (
            <ul className="space-y-1 text-xs max-h-40 overflow-y-auto">
              {outstandingTasks.map((t) => (
                <li key={t.id} className="flex items-center justify-between gap-2">
                  <span className="truncate text-[var(--text-primary)]">{t.title}</span>
                  <Badge>{t.priority}</Badge>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card className="space-y-2">
          <h2 className="text-sm font-semibold">
            Learning Achievements ({recentSessions.length} sessions)
          </h2>
          {recentSessions.length === 0 ? (
            <p className="text-xs text-[var(--text-muted)]">No learning sessions logged in this window.</p>
          ) : (
            <ul className="space-y-1.5 text-xs">
              {recentSessions.map((s) => (
                <li key={s.id}>
                  <span className="font-medium text-[var(--text-primary)]">{s.objective}</span>{' '}
                  <span className="font-mono text-[var(--text-muted)]">({s.durationMinutes}m)</span>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card className="space-y-2">
          <h2 className="text-sm font-semibold">
            Project Milestones Completed ({completedMilestones.length})
          </h2>
          {completedMilestones.length === 0 ? (
            <p className="text-xs text-[var(--text-muted)]">No completed milestones yet.</p>
          ) : (
            <ul className="space-y-1 text-xs">
              {completedMilestones.map((m, idx) => (
                <li key={idx}>
                  <span className="font-medium">{m.project}:</span> {m.milestone}
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      <Card className="space-y-3">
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
      </Card>
    </div>
  );
}
