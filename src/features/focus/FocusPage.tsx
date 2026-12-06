import { useEffect, useState } from 'react';
import { Clock, Maximize2, Minimize2, Pause, Play, RotateCcw, Square } from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { Input, NativeSelect } from '@/components/ui/Input';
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
    <div className={`space-y-5 ${fullScreen ? 'max-w-2xl mx-auto py-8' : ''}`}>
      <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-3">
        <div>
          <h1 className="text-[24px] font-semibold text-[var(--text-primary)] flex items-center gap-2">
            <Clock className="w-5 h-5 text-[var(--accent-primary)]" />
            Focus Sessions
          </h1>
          <p className="text-xs text-[var(--text-secondary)]">
            Timestamp-accurate timer that survives tab inactivity and page reloads.
          </p>
        </div>

        <Button
          size="sm"
          variant="secondary"
          icon={fullScreen ? <Minimize2 className="w-3.5 h-3.5" /> : <Maximize2 className="w-3.5 h-3.5" />}
          onClick={() => setFullScreen(!fullScreen)}
        >
          {fullScreen ? 'Exit Focus Mode' : 'Distraction-Free'}
        </Button>
      </div>

      <div className={`grid gap-4 ${fullScreen ? 'grid-cols-1' : 'grid-cols-1 lg:grid-cols-[1.2fr_1fr]'}`}>
        <Card className="space-y-5 text-center py-6">
          <div className="flex justify-center gap-2">
            <Button
              size="xs"
              variant={timer.phase === 'focus' ? 'primary' : 'secondary'}
              onClick={() => timer.switchPhase('focus')}
            >
              Focus ({timer.focusDurationMinutes}m)
            </Button>
            <Button
              size="xs"
              variant={timer.phase === 'break' ? 'primary' : 'secondary'}
              onClick={() => timer.switchPhase('break')}
            >
              Break ({timer.breakDurationMinutes}m)
            </Button>
          </div>

          <div>
            <div className="text-xs uppercase tracking-wider font-mono text-[var(--text-muted)]">
              {timer.phase === 'focus' ? 'Focus Block' : 'Recovery Break'}
            </div>
            <div
              aria-live="off"
              className="mt-2 font-mono text-[56px] sm:text-[64px] font-semibold tracking-tight text-[var(--text-primary)] leading-none"
            >
              {formatClock(remainingSeconds)}
            </div>
            <div className="mt-2 text-xs font-mono text-[var(--text-muted)]">
              Elapsed: {formatClock(elapsedSeconds)}
            </div>
          </div>

          <div className="flex flex-wrap justify-center gap-2">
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
              variant="outline"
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

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-left pt-4 border-t border-[var(--border-subtle)]">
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
        </Card>

        {!fullScreen && (
          <Card className="space-y-3">
            <h2 className="text-sm font-semibold">
              Recorded Session History ({snapshot.focusSessions.length})
            </h2>
            {snapshot.focusSessions.length === 0 ? (
              <p className="text-xs text-[var(--text-muted)]">
                No completed focus sessions yet.
              </p>
            ) : (
              <ul className="space-y-2 max-h-[420px] overflow-y-auto">
                {snapshot.focusSessions.map((fs) => (
                  <li
                    key={fs.id}
                    className="rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] p-2.5 text-xs space-y-1"
                  >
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
          </Card>
        )}
      </div>
    </div>
  );
}
