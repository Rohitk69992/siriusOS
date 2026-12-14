import { useMemo, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  ContentSection,
  InlineMetric,
  MinimalEmptyState,
  PageHeader,
} from '@/components/ui/WorkspacePrimitives';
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
        ...('totalTopics' in t ? t as typeof t & ReturnType<typeof calculateTrackProgress> : calculateTrackProgress(t)),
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
    <div className="space-y-6">
      <PageHeader
        title="Analytics"
        actions={
          <div className="flex items-center rounded-[6px] border border-[var(--border-subtle)] p-0.5 text-xs">
            {(['daily', 'weekly', 'monthly'] as const).map((w) => (
              <button
                key={w}
                type="button"
                onClick={() => setWindowFilter(w)}
                className={`rounded px-2.5 py-1 capitalize cursor-pointer transition-colors ${
                  windowFilter === w
                    ? 'bg-[var(--bg-active)] text-[var(--text-primary)] font-medium'
                    : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                }`}
              >
                {w}
              </button>
            ))}
          </div>
        }
      />

      {!metrics.hasAnyData ? (
        <MinimalEmptyState
          title="Not enough activity to display insights."
          description="As you create tasks, save resources, write notes, and log study or focus sessions, real progress analytics appear here."
        />
      ) : (
        <>
          <div className="flex flex-wrap items-baseline gap-x-8 gap-y-3 border-b border-[var(--border-subtle)] pb-4">
            <InlineMetric label="Completed Tasks" value={metrics.completedTasks} />
            <InlineMetric label="Pending Tasks" value={metrics.pendingTasks} />
            <InlineMetric label="Study Time" value={`${metrics.studyMinutes}m`} />
            <InlineMetric label="Focus Time" value={`${metrics.focusMinutes}m`} />
            <InlineMetric label="Saved Resources" value={metrics.resourcesTotal} />
            <InlineMetric label="Consumed" value={metrics.consumedResources} />
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-8">
            <ContentSection title="Activity Over Time">
              <div className="h-56 w-full pt-2">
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
            </ContentSection>

            <ContentSection title="Resources by Platform">
              {metrics.platformData.length === 0 ? (
                <p className="text-xs text-[var(--text-muted)] py-4">No resources saved yet.</p>
              ) : (
                <div className="h-56 w-full pt-2">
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
            </ContentSection>

            <ContentSection title="Resources by Collection">
              {metrics.collectionData.length === 0 ? (
                <p className="text-xs text-[var(--text-muted)]">No collection assignments yet.</p>
              ) : (
                <ul className="divide-y divide-[var(--border-subtle)] text-xs">
                  {metrics.collectionData.map((c) => (
                    <li key={c.name} className="flex items-center justify-between py-2">
                      <span className="text-[var(--text-primary)]">{c.name}</span>
                      <span className="font-mono text-[var(--accent-primary)]">{c.count}</span>
                    </li>
                  ))}
                </ul>
              )}
            </ContentSection>

            <ContentSection title="Project & Learning Progress">
              <div className="space-y-3 text-xs pt-1">
                {metrics.activeProjects.map((p) => (
                  <div key={p.name} className="space-y-1">
                    <div className="flex justify-between">
                      <span>{p.name}</span>
                      <span className="font-mono text-[var(--text-muted)]">{p.percentage}%</span>
                    </div>
                    <div className="h-[3px] rounded-full bg-[var(--border-subtle)] overflow-hidden">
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
                      <span className="font-mono text-[var(--text-muted)]">
                        {tr.completionPct}% · L{tr.averageCompetency}
                      </span>
                    </div>
                    <div className="h-[3px] rounded-full bg-[var(--border-subtle)] overflow-hidden">
                      <div
                        className="h-full bg-[var(--accent-primary)]"
                        style={{ width: `${tr.completionPct}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </ContentSection>
          </div>
        </>
      )}
    </div>
  );
}
