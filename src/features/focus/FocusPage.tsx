import { useEffect, useState } from 'react';
import { Maximize2, Minimize2, Pause, Play, RotateCcw, Square } from 'lucide-react';
import { ParticleMorphCanvas } from '@/components/spatial/ParticleMorphCanvas';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Input, NativeSelect } from '@/components/ui/Input';
import { SpatialSurface } from '@/components/ui/SpatialSurface';
import { PageHeader, SectionDivider } from '@/components/ui/WorkspacePrimitives';
import {
  useWorkspaceMutation,
  useWorkspacePreferences,
  useWorkspaceSnapshot,
} from '@/hooks/useWorkspaceData';
import { workspaceService } from '@/services/workspace';
import { useFocusStore } from '@/stores/useFocusStore';
import { useUIStore } from '@/stores/useUIStore';
import { formatTimestamp } from '@/utils/dates';

function formatClock(totalSeconds: number): string {
  const m = Math.floor(totalSeconds / 60);
  const s = totalSeconds % 60;
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
}

export function FocusPage() {
  const { data: snapshot } = useWorkspaceSnapshot();
  const { data: prefs } = useWorkspacePreferences();
  const pushToast = useUIStore((s) => s.pushToast);
  const fullScreen = useUIStore((s) => s.focusModeFullScreen);
  const setFullScreen = useUIStore((s) => s.setFocusModeFullScreen);

  const timer = useFocusStore();
  const [tick, setTick] = useState(0);
  const [notes, setNotes] = useState('');

  const recordSession = useWorkspaceMutation(
    (p: Parameters<typeof workspaceService.recordFocusSession>[0]) =>
      workspaceService.recordFocusSession(p),
  );

  // Tick every 500ms only to refresh UI display; elapsed math strictly reads Date.now()
  useEffect(() => {
    if (!timer.active || timer.paused) return;
    const id = setInterval(() => setTick((t) => t + 1), 500);
    return () => clearInterval(id);
  }, [timer.active, timer.paused]);

  const elapsedSeconds = timer.getElapsedSeconds();
  const remainingSeconds = timer.getRemainingSeconds();
  void tick;

  useEffect(() => {
    return () => {
      if (useUIStore.getState().focusModeFullScreen) {
        setFullScreen(false);
      }
    };
  }, [setFullScreen]);

  if (!snapshot) return null;

  const tz = prefs?.timezone ?? 'Asia/Kolkata';
  const df = prefs?.dateFormat ?? 'DD MMM YYYY';
  const openTasks = snapshot.tasks.filter((t) => !t.deletedAt && t.status !== 'done');
  const allTopics = snapshot.learningTracks
    .filter((tr) => !tr.deletedAt)
    .flatMap((tr) => tr.modules.flatMap((m) => m.topics.map((tp) => ({ track: tr.name, tp }))));

  const handleCompleteAndLog = async () => {
    const secs = timer.getElapsedSeconds();
    const targetSecs =
      (timer.phase === 'focus' ? timer.focusDurationMinutes : timer.breakDurationMinutes) * 60;
    const now = new Date();
    const started = new Date(now.getTime() - secs * 1000);

    await recordSession.mutateAsync({
      title: timer.title || 'Focus Session',
      focusDurationMinutes: timer.focusDurationMinutes,
      breakDurationMinutes: timer.breakDurationMinutes,
      startedAt: started.toISOString(),
      endedAt: now.toISOString(),
      elapsedSeconds: Math.max(60, secs),
      status: secs >= targetSecs ? 'completed' : 'ended_early',
      taskId: timer.taskId,
      topicId: timer.topicId,
      notes: notes.trim() || undefined,
    });
    timer.reset();
    setNotes('');
    setFullScreen(false);
    pushToast({ title: 'Focus session logged locally', variant: 'success' });
  };

  const totalPhaseSeconds = Math.max(
    60,
    (timer.phase === 'focus' ? timer.focusDurationMinutes : timer.breakDurationMinutes) * 60,
  );
  const progressFraction = Math.min(1, Math.max(0, 1 - remainingSeconds / totalPhaseSeconds));
  const ringCircumference = 2 * Math.PI * 108;

  return (
    <div className={`space-y-6 ${fullScreen ? 'max-w-3xl mx-auto py-8 w-full' : 'w-full'}`}>
      <PageHeader
        eyebrow="Deep Work Studio"
        title="Focus Sessions"
        subtitle="Distraction-free Pomodoro and focus interval console with authoritative timekeeping."
        actions={
          <Button
            size="sm"
            variant="secondary"
            icon={fullScreen ? <Minimize2 className="w-3.5 h-3.5" /> : <Maximize2 className="w-3.5 h-3.5" />}
            onClick={() => setFullScreen(!fullScreen)}
          >
            {fullScreen ? 'Exit Focus Mode' : 'Distraction-Free'}
          </Button>
        }
      />

      <div className={`grid gap-6 items-start ${fullScreen ? 'grid-cols-1' : 'grid-cols-1 lg:grid-cols-[minmax(0,1.35fr)_minmax(280px,0.85fr)]'}`}>
        <SpatialSurface level="panel" spotlight className="p-6 sm:p-8 space-y-7 text-center relative overflow-hidden">
          <div className="inline-flex justify-center gap-1 rounded-[var(--radius-sm)] border border-[var(--border-primary)] bg-[var(--bg-subtle)] p-1 relative z-10">
            <button
              type="button"
              onClick={() => timer.switchPhase('focus')}
              className={`rounded-[var(--radius-xs)] px-3.5 py-1 text-xs font-medium cursor-pointer transition-colors ${
                timer.phase === 'focus'
                  ? 'bg-[var(--bg-elevated)] text-[var(--text-primary)] shadow-[var(--shadow-sm)]'
                  : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
              }`}
            >
              Focus ({timer.focusDurationMinutes}m)
            </button>
            <button
              type="button"
              onClick={() => timer.switchPhase('break')}
              className={`rounded-[var(--radius-xs)] px-3.5 py-1 text-xs font-medium cursor-pointer transition-colors ${
                timer.phase === 'break'
                  ? 'bg-[var(--bg-elevated)] text-[var(--text-primary)] shadow-[var(--shadow-sm)]'
                  : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
              }`}
            >
              Break ({timer.breakDurationMinutes}m)
            </button>
          </div>

          {/* Celestial Focus Ring Dial */}
          <div className="relative mx-auto flex h-[268px] w-[268px] items-center justify-center">
            <div className="pointer-events-none absolute inset-0 rounded-full overflow-hidden opacity-90">
              <ParticleMorphCanvas
                formation={timer.phase === 'focus' ? 'focus_ring' : 'data_wave'}
                particleCount={240}
                interactive={!fullScreen}
                driftSpeed={timer.active && !timer.paused ? 0.85 : 0.25}
                opacity={0.78}
                pointSize={5.2}
                radiusScale={1.08}
                allowInFocus={false}
                className="w-full h-full"
              />
            </div>

            <svg
              className="pointer-events-none absolute inset-2 -rotate-90"
              viewBox="0 0 240 240"
              aria-hidden="true"
            >
              <circle
                cx="120"
                cy="120"
                r="108"
                fill="none"
                stroke="var(--border-primary)"
                strokeWidth="3"
                strokeOpacity="0.45"
              />
              <circle
                cx="120"
                cy="120"
                r="108"
                fill="none"
                stroke={timer.phase === 'focus' ? 'var(--accent-vibrant)' : 'var(--accent-cyan)'}
                strokeWidth="3.5"
                strokeLinecap="round"
                strokeDasharray={ringCircumference}
                strokeDashoffset={ringCircumference * (1 - progressFraction)}
                style={{ transition: 'stroke-dashoffset 0.6s ease' }}
              />
            </svg>

            <div className="relative z-10 flex flex-col items-center">
              <div className="text-[10.5px] uppercase tracking-[0.14em] font-mono text-[var(--accent-starlight)]">
                {timer.phase === 'focus' ? 'Focus Block' : 'Recovery Break'}
              </div>
              <div
                aria-live="off"
                className="mt-2 font-mono text-[52px] sm:text-[60px] font-light tracking-tight text-[var(--text-primary)] leading-none tabular-nums"
              >
                {formatClock(remainingSeconds)}
              </div>
              <div className="mt-2 text-xs font-mono text-[var(--text-muted)] tabular-nums">
                Elapsed: {formatClock(elapsedSeconds)}
              </div>
            </div>
          </div>

          <div className="flex flex-wrap justify-center gap-2.5">
            {!timer.active ? (
              <Button
                size="md"
                variant="primary"
                icon={<Play className="w-4 h-4" />}
                onClick={() => timer.start()}
              >
                Start Session
              </Button>
            ) : timer.paused ? (
              <Button
                size="md"
                variant="primary"
                icon={<Play className="w-4 h-4" />}
                onClick={() => timer.resume()}
              >
                Resume
              </Button>
            ) : (
              <Button
                size="md"
                variant="secondary"
                icon={<Pause className="w-4 h-4" />}
                onClick={() => timer.pause()}
              >
                Pause
              </Button>
            )}

            <Button
              size="md"
              variant="ghost"
              icon={<RotateCcw className="w-4 h-4" />}
              onClick={() => timer.reset()}
            >
              Reset
            </Button>

            {timer.active && (
              <Button
                size="md"
                variant="secondary"
                icon={<Square className="w-4 h-4" />}
                onClick={() => void handleCompleteAndLog()}
              >
                End &amp; Log
              </Button>
            )}
          </div>

          <SectionDivider />

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5 text-left">
            <Input
              label="Session Label"
              value={timer.title}
              onChange={(e) => timer.configure({ title: e.target.value })}
            />
            <div className="grid grid-cols-2 gap-2">
              <Input
                label="Focus (min)"
                type="number"
                min={5}
                max={180}
                value={String(timer.focusDurationMinutes)}
                onChange={(e) =>
                  timer.configure({ focusDurationMinutes: Math.max(1, Number(e.target.value) || 25) })
                }
              />
              <Input
                label="Break (min)"
                type="number"
                min={1}
                max={60}
                value={String(timer.breakDurationMinutes)}
                onChange={(e) =>
                  timer.configure({ breakDurationMinutes: Math.max(1, Number(e.target.value) || 5) })
                }
              />
            </div>

            <NativeSelect
              label="Associate Task"
              value={timer.taskId ?? ''}
              onChange={(e) => timer.configure({ taskId: e.target.value || null })}
            >
              <option value="">None</option>
              {openTasks.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.title}
                </option>
              ))}
            </NativeSelect>

            <NativeSelect
              label="Associate Learning Topic"
              value={timer.topicId ?? ''}
              onChange={(e) => timer.configure({ topicId: e.target.value || null })}
            >
              <option value="">None</option>
              {allTopics.map(({ track, tp }) => (
                <option key={tp.id} value={tp.id}>
                  {track} — {tp.title}
                </option>
              ))}
            </NativeSelect>

            <div className="sm:col-span-2">
              <Input
                label="Session Outcome Note"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="What did you accomplish during this block?"
              />
            </div>
          </div>
        </SpatialSurface>

        {!fullScreen && (
          <SpatialSurface level="workspace" className="p-5">
            <aside className="space-y-3">
              <h2 className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[var(--text-muted)]">
                Session History ({snapshot.focusSessions.length})
              </h2>
              {snapshot.focusSessions.length === 0 ? (
                <p className="text-xs text-[var(--text-muted)] py-2">
                  No completed focus sessions yet.
                </p>
              ) : (
                <ul className="divide-y divide-[var(--border-subtle)] max-h-[520px] overflow-y-auto">
                  {snapshot.focusSessions.map((fs) => (
                    <li key={fs.id} className="py-2.5 text-xs space-y-1">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-medium text-[var(--text-primary)]">{fs.title}</span>
                        <Badge variant={fs.status === 'completed' ? 'success' : 'neutral'}>
                          {Math.round(fs.elapsedSeconds / 60)}m
                        </Badge>
                      </div>
                      <div className="font-mono text-[11px] text-[var(--text-muted)]">
                        {formatTimestamp(fs.startedAt, tz, df)}
                      </div>
                      {fs.notes && <p className="text-[var(--text-secondary)]">{fs.notes}</p>}
                    </li>
                  ))}
                </ul>
              )}
            </aside>
          </SpatialSurface>
        )}
      </div>
    </div>
  );
}
