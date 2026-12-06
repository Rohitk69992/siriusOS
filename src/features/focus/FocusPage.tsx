import { useEffect, useState } from 'react';
import { Maximize2, Minimize2, Pause, Play, RotateCcw, Square } from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Input, NativeSelect } from '@/components/ui/Input';
import { PageHeader, SectionDivider } from '@/components/ui/WorkspacePrimitives';
import {
  useWorkspaceMutation,
  useWorkspacePreferences,
  useWorkspaceSnapshot,
} from '@/hooks/useWorkspaceData';
import { workspaceService } from '@/services/mock/mockWorkspaceService';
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

  return (
    <div className={`space-y-6 ${fullScreen ? 'max-w-2xl mx-auto py-8' : ''}`}>
      <PageHeader
        title="Focus Sessions"
        actions={
          <Button
            size="sm"
            variant="ghost"
            icon={fullScreen ? <Minimize2 className="w-3.5 h-3.5" /> : <Maximize2 className="w-3.5 h-3.5" />}
            onClick={() => setFullScreen(!fullScreen)}
          >
            {fullScreen ? 'Exit Focus Mode' : 'Distraction-Free'}
          </Button>
        }
      />

      <div className={`grid gap-8 ${fullScreen ? 'grid-cols-1' : 'grid-cols-1 lg:grid-cols-[1.2fr_1fr]'}`}>
        <div className="space-y-7 text-center py-6">
          <div className="inline-flex justify-center gap-1 rounded-[7px] border border-[var(--border-subtle)] p-0.5">
            <button
              type="button"
              onClick={() => timer.switchPhase('focus')}
              className={`rounded-[5px] px-3 py-1 text-xs font-medium cursor-pointer transition-colors ${
                timer.phase === 'focus'
                  ? 'bg-[var(--bg-active)] text-[var(--text-primary)]'
                  : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
              }`}
            >
              Focus ({timer.focusDurationMinutes}m)
            </button>
            <button
              type="button"
              onClick={() => timer.switchPhase('break')}
              className={`rounded-[5px] px-3 py-1 text-xs font-medium cursor-pointer transition-colors ${
                timer.phase === 'break'
                  ? 'bg-[var(--bg-active)] text-[var(--text-primary)]'
                  : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
              }`}
            >
              Break ({timer.breakDurationMinutes}m)
            </button>
          </div>

          <div>
            <div className="text-[11px] uppercase tracking-[0.12em] font-mono text-[var(--text-muted)]">
              {timer.phase === 'focus' ? 'Focus Block' : 'Recovery Break'}
            </div>
            <div
              aria-live="off"
              className="mt-3 font-mono text-[60px] sm:text-[72px] font-light tracking-tight text-[var(--text-primary)] leading-none tabular-nums"
            >
              {formatClock(remainingSeconds)}
            </div>
            <div className="mt-2.5 text-xs font-mono text-[var(--text-muted)]">
              Elapsed: {formatClock(elapsedSeconds)}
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
        </div>

        {!fullScreen && (
          <aside className="space-y-3 lg:border-l lg:border-[var(--border-subtle)] lg:pl-6">
            <h2 className="text-[11px] font-medium uppercase tracking-[0.06em] text-[var(--text-muted)]">
              Session History ({snapshot.focusSessions.length})
            </h2>
            {snapshot.focusSessions.length === 0 ? (
              <p className="text-xs text-[var(--text-muted)] py-2">
                No completed focus sessions yet.
              </p>
            ) : (
              <ul className="divide-y divide-[var(--border-subtle)] max-h-[460px] overflow-y-auto">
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
        )}
      </div>
    </div>
  );
}
