import { useMemo, useState } from 'react';
import { BarChart3 } from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { Card } from '@/components/ui/Card';
import { EmptyState } from '@/components/ui/Feedback';
import { useWorkspacePreferences, useWorkspaceSnapshot } from '@/hooks/useWorkspaceData';
import { addDaysToDateKey, getTodayDateKey } from '@/utils/dates';
import { calculateProjectProgress, calculateTrackProgress } from '@/utils/progress';

export function AnalyticsPage() {
  const { data: snapshot } = useWorkspaceSnapshot();
  const { data: prefs } = useWorkspacePreferences();
  const [windowFilter, setWindowFilter] = useState<'daily' | 'weekly' | 'monthly'>('weekly');

  const tz = prefs?.timezone ?? 'Asia/Kolkata';
  const todayKey = getTodayDateKey(tz);
  const lookbackDays = windowFilter === 'daily' ? 1 : windowFilter === 'weekly' ? 7 : 30;
  const cutoffKey = addDaysToDateKey(todayKey, -lookbackDays);

  const metrics = useMemo(() => {
    if (!snapshot) return null;

    const tasks = snapshot.tasks.filter((t) => !t.deletedAt);
    const completedTasks = tasks.filter((t) => t.status === 'done').length;
    const pendingTasks = tasks.filter((t) => t.status !== 'done').length;

    const resources = snapshot.resources.filter((r) => !r.deletedAt);
    const consumedResources = resources.filter((r) => r.status === 'completed').length;

    const studyMinutes = snapshot.learningSessions
      .filter((s) => s.startTime.slice(0, 10) >= cutoffKey)
      .reduce((acc, s) => acc + s.durationMinutes, 0);

    const focusMinutes = Math.round(
      snapshot.focusSessions
        .filter((f) => f.startedAt.slice(0, 10) >= cutoffKey)
        .reduce((acc, f) => acc + f.elapsedSeconds, 0) / 60,
    );

    const byPlatformMap = new Map<string, number>();
    for (const r of resources) {
      byPlatformMap.set(r.sourcePlatform, (byPlatformMap.get(r.sourcePlatform) ?? 0) + 1);
    }
    const platformData = Array.from(byPlatformMap.entries()).map(([name, count]) => ({
      name,
      count,
    }));

    const colNameMap = new Map(snapshot.collections.map((c) => [c.id, c.name]));
    const byColMap = new Map<string, number>();
    for (const r of resources) {
      const label = r.collectionId ? (colNameMap.get(r.collectionId) ?? 'Other') : 'Unassigned';
      byColMap.set(label, (byColMap.get(label) ?? 0) + 1);
    }
    const collectionData = Array.from(byColMap.entries()).map(([name, count]) => ({
      name,
      count,
    }));

    // Activity over time buckets (last N days, capped at 10 bars for readability)
    const activityBuckets = new Map<string, number>();
    for (let i = Math.min(lookbackDays, 10) - 1; i >= 0; i -= 1) {
      const k = addDaysToDateKey(todayKey, -i);
      activityBuckets.set(k, 0);
    }
    for (const a of snapshot.activities) {
      const d = a.timestamp.slice(0, 10);
      if (activityBuckets.has(d)) {
        activityBuckets.set(d, (activityBuckets.get(d) ?? 0) + 1);
      }
    }
    const activitySeries = Array.from(activityBuckets.entries()).map(([date, events]) => ({
      date: date.slice(5),
      events,
    }));

    const activeProjects = snapshot.projects
      .filter((p) => !p.deletedAt)
      .map((p) => ({
        name: p.name,
        ...calculateProjectProgress(p, tasks),
      }));

    const learningTracks = snapshot.learningTracks
      .filter((t) => !t.deletedAt)
      .map((t) => ({
        name: t.name,
        ...calculateTrackProgress(t),
      }));

    return {
      completedTasks,
      pendingTasks,
      resourcesTotal: resources.length,
      consumedResources,
      studyMinutes,
      focusMinutes,
      platformData,
      collectionData,
      activitySeries,
      activeProjects,
      learningTracks,
      hasAnyData:
        tasks.length + resources.length + snapshot.notes.length + snapshot.learningTracks.length > 0,
    };
  }, [snapshot, cutoffKey, lookbackDays, todayKey]);

  if (!snapshot || !metrics) return null;

  return (
    <div className="space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-[var(--border-subtle)] pb-3">
        <div>
          <h1 className="text-[24px] font-semibold text-[var(--text-primary)] flex items-center gap-2">
            <BarChart3 className="w-5 h-5 text-[var(--accent-primary)]" />
            Analytics
          </h1>
          <p className="text-xs text-[var(--text-secondary)]">
            Metrics derived strictly from persisted workspace records. Zero fabricated figures.
          </p>
        </div>

        <div className="flex items-center rounded-[6px] border border-[var(--border-primary)] bg-[var(--bg-surface)] p-0.5 text-xs">
          {(['daily', 'weekly', 'monthly'] as const).map((w) => (
            <button
              key={w}
              type="button"
              onClick={() => setWindowFilter(w)}
              className={`rounded px-2.5 py-1 capitalize cursor-pointer ${
                windowFilter === w
                  ? 'bg-[var(--accent-soft)] text-[var(--accent-primary)] font-medium'
                  : 'text-[var(--text-muted)]'
              }`}
            >
              {w}
            </button>
          ))}
        </div>
      </div>

      {!metrics.hasAnyData ? (
        <EmptyState
          icon={<BarChart3 className="w-5 h-5" />}
          title="Not enough activity to display insights."
          description="As you create tasks, save resources, write notes, and log study or focus sessions, real progress analytics appear here."
        />
      ) : (
        <>
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
            <MetricBox label="Completed Tasks" value={String(metrics.completedTasks)} />
            <MetricBox label="Pending Tasks" value={String(metrics.pendingTasks)} />
            <MetricBox label="Study Time" value={`${metrics.studyMinutes}m`} />
            <MetricBox label="Focus Time" value={`${metrics.focusMinutes}m`} />
            <MetricBox label="Saved Resources" value={String(metrics.resourcesTotal)} />
            <MetricBox label="Consumed" value={String(metrics.consumedResources)} />
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <Card className="space-y-3">
              <h2 className="text-sm font-semibold">Activity Over Time</h2>
              <div className="h-56 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={metrics.activitySeries}>
                    <CartesianGrid stroke="var(--border-subtle)" strokeDasharray="3 3" />
                    <XAxis dataKey="date" stroke="var(--text-muted)" fontSize={11} />
                    <YAxis stroke="var(--text-muted)" fontSize={11} allowDecimals={false} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: 'var(--bg-elevated)',
                        borderColor: 'var(--border-primary)',
                        fontSize: 12,
                      }}
                    />
                    <Bar dataKey="events" fill="var(--accent-primary)" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Card>

            <Card className="space-y-3">
              <h2 className="text-sm font-semibold">Resources by Platform</h2>
              {metrics.platformData.length === 0 ? (
                <p className="text-xs text-[var(--text-muted)]">No resources saved yet.</p>
              ) : (
                <div className="h-56 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={metrics.platformData}>
                      <CartesianGrid stroke="var(--border-subtle)" strokeDasharray="3 3" />
                      <XAxis dataKey="name" stroke="var(--text-muted)" fontSize={11} />
                      <YAxis stroke="var(--text-muted)" fontSize={11} allowDecimals={false} />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: 'var(--bg-elevated)',
                          borderColor: 'var(--border-primary)',
                          fontSize: 12,
                        }}
                      />
                      <Bar dataKey="count" fill="var(--status-info)" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </Card>

            <Card className="space-y-3">
              <h2 className="text-sm font-semibold">Resources by Collection</h2>
              {metrics.collectionData.length === 0 ? (
                <p className="text-xs text-[var(--text-muted)]">No collection assignments yet.</p>
              ) : (
                <ul className="space-y-2 text-xs">
                  {metrics.collectionData.map((c) => (
                    <li key={c.name} className="flex items-center justify-between">
                      <span className="text-[var(--text-primary)]">{c.name}</span>
                      <span className="font-mono text-[var(--accent-primary)]">{c.count}</span>
                    </li>
                  ))}
                </ul>
              )}
            </Card>

            <Card className="space-y-3">
              <h2 className="text-sm font-semibold">Project &amp; Learning Progress</h2>
              <div className="space-y-2 text-xs">
                {metrics.activeProjects.map((p) => (
                  <div key={p.name} className="space-y-1">
                    <div className="flex justify-between">
                      <span>{p.name}</span>
                      <span className="font-mono">{p.percentage}%</span>
                    </div>
                    <div className="h-1.5 rounded-full bg-[var(--bg-elevated)] overflow-hidden">
                      <div
                        className="h-full bg-[var(--status-success)]"
                        style={{ width: `${p.percentage}%` }}
                      />
                    </div>
                  </div>
                ))}
                {metrics.learningTracks.map((tr) => (
                  <div key={tr.name} className="space-y-1">
                    <div className="flex justify-between">
                      <span>{tr.name}</span>
                      <span className="font-mono">
                        {tr.completionPct}% · Avg L{tr.averageCompetency}
                      </span>
                    </div>
                    <div className="h-1.5 rounded-full bg-[var(--bg-elevated)] overflow-hidden">
                      <div
                        className="h-full bg-[var(--accent-primary)]"
                        style={{ width: `${tr.completionPct}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}

function MetricBox({ label, value }: { label: string; value: string }) {
  return (
    <Card padding="sm">
      <div className="text-[11px] text-[var(--text-muted)]">{label}</div>
      <div className="mt-1 text-xl font-semibold font-mono text-[var(--text-primary)]">
        {value}
      </div>
    </Card>
  );
}
