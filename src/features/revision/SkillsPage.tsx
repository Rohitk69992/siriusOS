import { Link } from 'react-router-dom';
import { MinimalEmptyState, PageHeader, SectionDivider } from '@/components/ui/WorkspacePrimitives';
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
      ) : (
        <div className="space-y-6">
          {tracks.map((tr, idx) => {
            const summary = calculateTrackProgress(tr);
            const topics = tr.modules.flatMap((m) => m.topics);
            return (
              <section key={tr.id} className="space-y-3">
                {idx > 0 && <SectionDivider />}
                <div className="flex flex-wrap items-baseline justify-between gap-2 pt-1">
                  <div>
                    <h2 className="text-[15.5px] font-medium text-[var(--text-primary)]">
                      {tr.name}
                    </h2>
                    <p className="text-xs text-[var(--text-muted)]">
                      Avg Level {summary.averageCompetency} / 5 ·{' '}
                      {summary.masteredTopics} of {summary.totalTopics} topics at Level 4+
                    </p>
                  </div>
                  <span className="font-mono text-xs text-[var(--accent-primary)]">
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
                            className={`h-2 w-3 rounded-[2px] ${
                              bar <= tp.competencyLevel
                                ? 'bg-[var(--accent-primary)]'
                                : 'bg-[var(--border-subtle)]'
                            }`}
                          />
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              </section>
            );
          })}
        </div>
      )}
    </div>
  );
}
