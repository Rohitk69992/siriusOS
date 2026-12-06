import { Link } from 'react-router-dom';
import { Award } from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import { Card } from '@/components/ui/Card';
import { EmptyState } from '@/components/ui/Feedback';
import { useWorkspaceSnapshot } from '@/hooks/useWorkspaceData';
import { COMPETENCY_LABELS, calculateTrackProgress } from '@/utils/progress';

export function SkillsPage() {
  const { data: snapshot } = useWorkspaceSnapshot();
  if (!snapshot) return null;

  const tracks = snapshot.learningTracks.filter((t) => !t.deletedAt && !t.archivedAt);

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-3">
        <div>
          <h1 className="text-[24px] font-semibold text-[var(--text-primary)] flex items-center gap-2">
            <Award className="w-5 h-5 text-[var(--accent-primary)]" />
            Skills &amp; Competency Matrix
          </h1>
          <p className="text-xs text-[var(--text-secondary)]">
            Structured view derived directly from Learning OS topic competencies (Levels 0–5).
          </p>
        </div>
        <Link to="/learning" className="text-xs text-[var(--accent-primary)] hover:underline">
          Manage in Learning OS →
        </Link>
      </div>

      {tracks.length === 0 ? (
        <EmptyState
          icon={<Award className="w-5 h-5" />}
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
        <div className="space-y-4">
          {tracks.map((tr) => {
            const summary = calculateTrackProgress(tr);
            const topics = tr.modules.flatMap((m) => m.topics);
            return (
              <Card key={tr.id} className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h2 className="text-[15.5px] font-semibold text-[var(--text-primary)]">
                      {tr.name}
                    </h2>
                    <p className="text-xs text-[var(--text-muted)]">
                      Avg Competency: Level {summary.averageCompetency} / 5 ·{' '}
                      {summary.masteredTopics} of {summary.totalTopics} topics at Level 4+
                    </p>
                  </div>
                  <Badge variant="accent">Completion: {summary.completionPct}%</Badge>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                  {topics.map((tp) => (
                    <div
                      key={tp.id}
                      className="flex items-center justify-between gap-3 rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-3 py-2 text-xs"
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
                            className={`h-2.5 w-3 rounded-[2px] ${
                              bar <= tp.competencyLevel
                                ? 'bg-[var(--accent-primary)]'
                                : 'bg-[var(--bg-elevated)]'
                            }`}
                          />
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}
