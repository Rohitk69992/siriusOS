import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { Check, Pause, Play, RotateCcw } from 'lucide-react';
import { Button } from '@/components/ui/Button';
import { NativeSelect } from '@/components/ui/Input';
import { useEffectiveMotion } from '@/hooks/useEffectiveMotion';
import { useWorkspaceMutation } from '@/hooks/useWorkspaceData';
import { workspaceService } from '@/services/mock/mockWorkspaceService';
import { useFocusStore } from '@/stores/useFocusStore';
import { useUIStore } from '@/stores/useUIStore';
import type { WorkspaceSnapshot } from '@/types/domain';
import type { WorkspacePreferences } from '@/types/settings';

function formatClock(totalSeconds: number): string {
  const m = Math.floor(totalSeconds / 60);
  const s = totalSeconds % 60;
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
}

function getDateKeyForTimestamp(iso: string, timeZone: string): string {
  try {
    const parts = new Intl.DateTimeFormat('en-CA', {
      timeZone,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
    }).formatToParts(new Date(iso));
    const y = parts.find((p) => p.type === 'year')?.value;
    const m = parts.find((p) => p.type === 'month')?.value;
    const d = parts.find((p) => p.type === 'day')?.value;
    if (y && m && d) return `${y}-${m}-${d}`;
  } catch {
    // Fallback
  }
  return iso.slice(0, 10);
}

export interface FocusWidgetProps {
  snapshot: WorkspaceSnapshot;
  prefs?: WorkspacePreferences;
  todayKey: string;
}

export function FocusWidget({ snapshot, prefs, todayKey }: FocusWidgetProps) {
  const timer = useFocusStore();
  const pushToast = useUIStore((s) => s.pushToast);
  const { mode } = useEffectiveMotion();
  const [tick, setTick] = useState(0);

  const recordSession = useWorkspaceMutation(
    (p: Parameters<typeof workspaceService.recordFocusSession>[0]) =>
      workspaceService.recordFocusSession(p),
  );

  useEffect(() => {
    if (!timer.active || timer.paused) return;
    const id = setInterval(() => setTick((t) => t + 1), 500);
    return () => clearInterval(id);
  }, [timer.active, timer.paused]);

  void tick;
  const tz = prefs?.timezone ?? 'Asia/Kolkata';

  const openTasks = useMemo(
    () => snapshot.tasks.filter((t) => !t.deletedAt && !t.archivedAt && t.status !== 'done'),
    [snapshot.tasks],
  );

  const todayMinutes = useMemo(() => {
    const secs = snapshot.focusSessions
      .filter((s) => getDateKeyForTimestamp(s.endedAt || s.startedAt, tz) === todayKey)
      .reduce((acc, s) => acc + (s.elapsedSeconds ?? 0), 0);
    return Math.round(secs / 60);
  }, [snapshot.focusSessions, tz, todayKey]);

  const elapsedSeconds = timer.getElapsedSeconds();
  const remainingSeconds = timer.getRemainingSeconds();
  const targetSeconds =
    (timer.phase === 'focus' ? timer.focusDurationMinutes : timer.breakDurationMinutes) * 60;
  const progressFraction = targetSeconds > 0 ? Math.min(1, elapsedSeconds / targetSeconds) : 0;

  const radius = 21;
  const circumference = 2 * Math.PI * radius;
  const dashOffset = circumference * (1 - progressFraction);

  const handleCompleteAndLog = async () => {
    const secs = timer.getElapsedSeconds();
    const now = new Date();
    const started = new Date(now.getTime() - secs * 1000);
    await recordSession.mutateAsync({
      title: timer.title || 'Focus Session',
      focusDurationMinutes: timer.focusDurationMinutes,
      breakDurationMinutes: timer.breakDurationMinutes,
      startedAt: started.toISOString(),
      endedAt: now.toISOString(),
      elapsedSeconds: Math.max(60, secs),
      status: secs >= targetSeconds ? 'completed' : 'ended_early',
      taskId: timer.taskId,
      topicId: timer.topicId,
    });
    timer.reset();
    pushToast({ title: 'Focus session logged', variant: 'success' });
  };

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2.5 min-w-0">
          {/* Subtle animated circular progress ring */}
          <div className="relative flex h-12 w-12 shrink-0 items-center justify-center">
            <svg className="h-12 w-12 -rotate-90" viewBox="0 0 48 48" aria-hidden="true">
              <circle
                cx="24"
                cy="24"
                r={radius}
                fill="none"
                stroke="var(--border-subtle)"
                strokeWidth="3"
              />
              <circle
                cx="24"
                cy="24"
                r={radius}
                fill="none"
                stroke={timer.phase === 'focus' ? 'var(--accent-primary)' : 'var(--status-success)'}
                strokeWidth="3"
                strokeLinecap="round"
                strokeDasharray={circumference}
                strokeDashoffset={dashOffset}
                className={mode === 'off' ? '' : 'transition-[stroke-dashoffset] duration-300 ease-out'}
              />
            </svg>
            <span className="pointer-events-none absolute inset-0 flex items-center justify-center font-mono text-[9.5px] uppercase text-[var(--text-muted)]">
              {timer.phase === 'focus' ? 'FOC' : 'BRK'}
            </span>
          </div>

          <div className="min-w-0">
            <div
              aria-live="off"
              className="font-mono text-[22px] font-light leading-none tracking-tight text-[var(--text-primary)] tabular-nums"
            >
              {formatClock(remainingSeconds)}
            </div>
            <div className="mt-1 text-[11px] text-[var(--text-muted)] whitespace-nowrap">
              {!timer.active
                ? `Ready · ${todayMinutes}m today`
                : timer.paused
                  ? `Paused · ${todayMinutes}m today`
                  : `Active · ${todayMinutes}m today`}
            </div>
          </div>
        </div>

        <div className="flex items-center gap-1 shrink-0">
          {!timer.active ? (
            <Button
              size="xs"
              variant="primary"
              icon={<Play className="w-3 h-3" />}
              aria-label="Start focus timer"
              onClick={() => timer.start()}
            >
              Start
            </Button>
          ) : timer.paused ? (
            <Button
              size="xs"
              variant="primary"
              icon={<Play className="w-3 h-3" />}
              aria-label="Resume focus timer"
              onClick={() => timer.resume()}
            >
              Resume
            </Button>
          ) : (
            <Button
              size="xs"
              variant="secondary"
              icon={<Pause className="w-3 h-3" />}
              aria-label="Pause focus timer"
              onClick={() => timer.pause()}
            >
              Pause
            </Button>
          )}
          {timer.active && (
            <Button
              size="xs"
              variant="ghost"
              aria-label="Log and complete focus session"
              title="Complete & log session"
              icon={<Check className="w-3.5 h-3.5 text-[var(--status-success)]" />}
              onClick={handleCompleteAndLog}
            />
          )}
          {timer.active && (
            <Button
              size="xs"
              variant="ghost"
              aria-label="Reset focus timer"
              title="Reset timer"
              icon={<RotateCcw className="w-3 h-3" />}
              onClick={() => timer.reset()}
            />
          )}
        </div>
      </div>

      {/* Associated task + full Focus view link */}
      <div className="flex items-center justify-between gap-2">
        <div className="flex-1 min-w-0">
          <NativeSelect
            aria-label="Associate task with focus session"
            value={timer.taskId ?? ''}
            onChange={(e) => timer.configure({ taskId: e.target.value || null })}
            className="h-7 text-[11.5px]"
          >
            <option value="">No linked task</option>
            {openTasks.slice(0, 15).map((t) => (
              <option key={t.id} value={t.id}>
                {t.title}
              </option>
            ))}
          </NativeSelect>
        </div>
        <Link
          to="/execution/focus"
          className="text-[11.5px] text-[var(--text-muted)] hover:text-[var(--text-primary)] shrink-0 transition-colors"
        >
          Full Focus →
        </Link>
      </div>
    </div>
  );
}
