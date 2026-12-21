import { Link } from 'react-router-dom';
import { SpatialSurface } from '@/components/ui/SpatialSurface';
import { MinimalEmptyState, PageHeader } from '@/components/ui/WorkspacePrimitives';
import { useWorkspaceSnapshot } from '@/hooks/useWorkspaceData';
import { COMPETENCY_LABELS, calculateTrackProgress } from '@/utils/progress';

export function SkillsPage() {
  const { data: snapshot } = useWorkspaceSnapshot();
  if (!snapshot) return null;

  const tracks = snapshot.learningTracks.filter((t) => !t.deletedAt && !t.archivedAt);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Skills & Competency Matrix"
        actions={
          <Link to="/learning" className="text-xs text-[var(--accent-primary)] hover:underline">
            Manage in Learning OS →
          </Link>
        }
      />

      {tracks.length === 0 ? (
        <SpatialSurface level="workspace" className="p-6">
          <MinimalEmptyState
            title="No skill tracks created."
            description="Add learning tracks and topics inside Learning OS to track competency progression here."
            action={
              <Link
                to="/learning"
                className="text-xs font-medium text-[var(--accent-primary)] hover:underline"
              >
                Create learning track →
              </Link>
            }
          />
        </SpatialSurface>
      ) : (
        <div className="space-y-5">
          {tracks.map((tr) => {
            const summary = calculateTrackProgress(tr);
            const topics = tr.modules.flatMap((m) => m.topics);
            return (
              <SpatialSurface key={tr.id} level="workspace" className="p-5 space-y-4">
                <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-[var(--border-subtle)] pb-3">
                  <div>
                    <h2 className="text-[16px] font-semibold text-[var(--text-primary)] tracking-tight">
                      {tr.name}
                    </h2>
                    <p className="text-xs text-[var(--text-muted)] mt-0.5 tabular-nums">
                      Avg Level {summary.averageCompetency} / 5 ·{' '}
                      {summary.masteredTopics} of {summary.totalTopics} topics at Level 4+
                    </p>
                  </div>
                  <span className="font-mono text-xs font-medium tabular-nums text-[var(--accent-starlight)]">
                    {summary.completionPct}% complete
                  </span>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-x-8 divide-y md:divide-y-0 divide-[var(--border-subtle)]">
                  {topics.map((tp) => (
                    <div
                      key={tp.id}
                      className="flex items-center justify-between gap-3 py-2.5 border-b border-[var(--border-subtle)] text-xs"
                    >
                      <div className="min-w-0">
                        <div className="font-medium text-[var(--text-primary)] truncate">
                          {tp.title}
                        </div>
                        <div className="text-[11px] text-[var(--text-muted)]">
                          {COMPETENCY_LABELS[tp.competencyLevel]}
                        </div>
                      </div>
                      <div className="flex items-center gap-1 shrink-0" aria-label={`Level ${tp.competencyLevel} of 5`}>
                        {[1, 2, 3, 4, 5].map((bar) => (
                          <span
                            key={bar}
                            className={`h-2 w-3.5 rounded-[2px] transition-colors ${
                              bar <= tp.competencyLevel
                                ? 'bg-gradient-to-t from-[var(--accent-primary)] to-[var(--accent-starlight)]'
                                : 'bg-[var(--bg-surface)] border border-[var(--border-subtle)]'
                            }`}
                          />
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              </SpatialSurface>
            );
          })}
        </div>
      )}
    </div>
  );
}
