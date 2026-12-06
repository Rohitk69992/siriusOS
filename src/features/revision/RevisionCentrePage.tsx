import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Eye, Plus, RefreshCw } from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { EmptyState } from '@/components/ui/Feedback';
import { Input, Textarea } from '@/components/ui/Input';
import {
  useWorkspaceMutation,
  useWorkspacePreferences,
  useWorkspaceSnapshot,
} from '@/hooks/useWorkspaceData';
import { workspaceService } from '@/services/mock/mockWorkspaceService';
import { useUIStore } from '@/stores/useUIStore';
import type { LearningTopic, LearningTrack } from '@/types/domain';
import { addDaysToDateKey, compareDateKeys, formatDateKey, getTodayDateKey } from '@/utils/dates';
import { generateId } from '@/utils/uuid';

export function RevisionCentrePage() {
  const { data: snapshot } = useWorkspaceSnapshot();
  const { data: prefs } = useWorkspacePreferences();
  const pushToast = useUIStore((s) => s.pushToast);

  const [filter, setFilter] = useState<'due' | 'upcoming' | 'difficult' | 'all'>('due');
  const [revealedAnswers, setRevealedAnswers] = useState<Record<string, boolean>>({});
  const [questionPrompts, setQuestionPrompts] = useState<Record<string, string>>({});
  const [questionAnswers, setQuestionAnswers] = useState<Record<string, string>>({});
  const [recallNotes, setRecallNotes] = useState<Record<string, string>>({});

  const updateTrack = useWorkspaceMutation(
    ({ id, patch }: { id: string; patch: Partial<LearningTrack> }) =>
      workspaceService.updateLearningTrack(id, patch),
  );

  if (!snapshot) return null;

  const tz = prefs?.timezone ?? 'Asia/Kolkata';
  const df = prefs?.dateFormat ?? 'DD MMM YYYY';
  const todayKey = getTodayDateKey(tz);
  const intervals = prefs?.revisionIntervalsDays ?? [1, 3, 7, 14, 30];

  const allEntries = snapshot.learningTracks
    .filter((tr) => !tr.deletedAt)
    .flatMap((tr) =>
      tr.modules.flatMap((m) =>
        m.topics.map((topic) => ({ track: tr, moduleId: m.id, topic })),
      ),
    );

  const visibleEntries = allEntries.filter(({ topic }) => {
    const isDue =
      !topic.nextRevisionDate || compareDateKeys(topic.nextRevisionDate, todayKey) <= 0;
    const isDifficult =
      (topic.recallConfidence !== undefined && topic.recallConfidence <= 2) ||
      topic.competencyLevel <= 2;
    if (filter === 'due') return isDue;
    if (filter === 'upcoming') return Boolean(topic.nextRevisionDate) && !isDue;
    if (filter === 'difficult') return isDifficult;
    return true;
  });

  const patchTopic = (
    track: LearningTrack,
    moduleId: string,
    topicId: string,
    updater: (t: LearningTopic) => LearningTopic,
  ) => {
    updateTrack.mutate({
      id: track.id,
      patch: {
        modules: track.modules.map((m) =>
          m.id === moduleId
            ? { ...m, topics: m.topics.map((tp) => (tp.id === topicId ? updater(tp) : tp)) }
            : m,
        ),
      },
    });
  };

  const recordRecallAttempt = (
    track: LearningTrack,
    moduleId: string,
    topic: LearningTopic,
    confidence: 1 | 2 | 3 | 4 | 5,
  ) => {
    const currentInterval = topic.revisionIntervalDays ?? intervals[0] ?? 1;
    let nextInterval = intervals[0] ?? 1;
    if (confidence >= 4) {
      const idx = intervals.findIndex((d) => d > currentInterval);
      nextInterval = idx >= 0 ? intervals[idx] : intervals[intervals.length - 1] ?? 30;
    } else if (confidence === 3) {
      nextInterval = currentInterval;
    }
    const nextDate = addDaysToDateKey(todayKey, nextInterval);
    const note = (recallNotes[topic.id] ?? '').trim();

    patchTopic(track, moduleId, topic.id, (tp) => ({
      ...tp,
      recallConfidence: confidence,
      revisionIntervalDays: nextInterval,
      nextRevisionDate: nextDate,
      lastRevisedAt: new Date().toISOString(),
      revisionHistory: [
        {
          id: generateId(),
          timestamp: new Date().toISOString(),
          confidence,
          notes: note || `Rated recall ${confidence}/5`,
          nextDate,
        },
        ...tp.revisionHistory,
      ],
    }));

    setRecallNotes((prev) => ({ ...prev, [topic.id]: '' }));
    pushToast({
      title: `Scheduled next revision in ${nextInterval} day(s) (${formatDateKey(nextDate, df)})`,
      variant: 'success',
    });
  };

  return (
    <div className="space-y-4">
      <div className="border-b border-[var(--border-subtle)] pb-3">
        <h1 className="text-[24px] font-semibold text-[var(--text-primary)] flex items-center gap-2">
          <RefreshCw className="w-5 h-5 text-[var(--accent-primary)]" />
          Revision Centre
        </h1>
        <p className="text-xs text-[var(--text-secondary)]">
          Deterministic active recall queue ({intervals.join('d → ')}d intervals) using your own practice questions.
        </p>
      </div>

      <div className="flex flex-wrap gap-1.5">
        {(
          [
            { id: 'due', label: 'Due Today / Overdue' },
            { id: 'upcoming', label: 'Upcoming' },
            { id: 'difficult', label: 'Difficult Topics' },
            { id: 'all', label: 'All Topics' },
          ] as const
        ).map((tab) => (
          <button
            key={tab.id}
            type="button"
            onClick={() => setFilter(tab.id)}
            className={`rounded-[6px] border px-2.5 py-1 text-xs font-medium cursor-pointer ${
              filter === tab.id
                ? 'bg-[var(--accent-soft)] border-[var(--accent-border)] text-[var(--accent-primary)]'
                : 'bg-[var(--bg-surface)] border-[var(--border-primary)] text-[var(--text-secondary)]'
            }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {visibleEntries.length === 0 ? (
        <EmptyState
          icon={<RefreshCw className="w-5 h-5" />}
          title={
            allEntries.length === 0
              ? 'No revision topics scheduled yet.'
              : 'No topics in this revision filter'
          }
          description="Add learning tracks and topics in Learning OS to build your spaced-repetition revision schedule."
          action={
            <Link
              to="/learning"
              className="text-xs font-medium text-[var(--accent-primary)] hover:underline"
            >
              Open Learning OS →
            </Link>
          }
        />
      ) : (
        <div className="space-y-3">
          {visibleEntries.map(({ track, moduleId, topic }) => (
            <Card key={topic.id} className="space-y-3">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                <div>
                  <div className="flex items-center gap-1.5 flex-wrap">
                    <Badge variant="accent">{track.name}</Badge>
                    <Badge>Competency L{topic.competencyLevel}</Badge>
                    {topic.nextRevisionDate && (
                      <span className="font-mono text-[11px] text-[var(--text-muted)]">
                        Next: {formatDateKey(topic.nextRevisionDate, df)}
                      </span>
                    )}
                  </div>
                  <h2 className="text-[15.5px] font-semibold text-[var(--text-primary)] mt-1">
                    {topic.title}
                  </h2>
                </div>

                <div className="flex items-center gap-2">
                  <Input
                    aria-label={`Manual revision date for ${topic.title}`}
                    type="date"
                    value={topic.nextRevisionDate ?? ''}
                    onChange={(e) =>
                      patchTopic(track, moduleId, topic.id, (tp) => ({
                        ...tp,
                        nextRevisionDate: e.target.value || null,
                      }))
                    }
                  />
                </div>
              </div>

              {/* Linked notes & resources */}
              {(topic.noteIds.length > 0 || topic.resourceIds.length > 0) && (
                <div className="flex flex-wrap gap-2 text-xs">
                  {topic.noteIds.map((nid) => {
                    const n = snapshot.notes.find((x) => x.id === nid);
                    if (!n) return null;
                    return (
                      <Link
                        key={nid}
                        to={`/knowledge/notes/${nid}`}
                        className="text-[var(--accent-primary)] hover:underline"
                      >
                        Note: {n.title}
                      </Link>
                    );
                  })}
                  {topic.resourceIds.map((rid) => {
                    const r = snapshot.resources.find((x) => x.id === rid);
                    if (!r) return null;
                    return (
                      <Link
                        key={rid}
                        to={`/knowledge/vault/${rid}`}
                        className="text-[var(--status-info)] hover:underline"
                      >
                        Resource: {r.title}
                      </Link>
                    );
                  })}
                </div>
              )}

              {/* Owner-authored Practice Questions */}
              <div className="space-y-2 border-t border-[var(--border-subtle)] pt-2.5">
                <div className="text-xs font-semibold text-[var(--text-secondary)]">
                  Practice Questions ({topic.practiceQuestions.length})
                </div>
                {topic.practiceQuestions.map((pq) => {
                  const shown = Boolean(revealedAnswers[pq.id]);
                  return (
                    <div
                      key={pq.id}
                      className="rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] p-2.5 text-xs space-y-1.5"
                    >
                      <div className="font-medium text-[var(--text-primary)]">{pq.prompt}</div>
                      {shown ? (
                        <p className="text-[var(--status-success)] bg-[var(--status-success-soft)] rounded p-2">
                          {pq.answer}
                        </p>
                      ) : (
                        <Button
                          size="xs"
                          variant="ghost"
                          icon={<Eye className="w-3 h-3" />}
                          onClick={() =>
                            setRevealedAnswers((prev) => ({ ...prev, [pq.id]: true }))
                          }
                        >
                          Reveal Answer
                        </Button>
                      )}
                    </div>
                  );
                })}

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  <Input
                    placeholder="Add practice question…"
                    value={questionPrompts[topic.id] ?? ''}
                    onChange={(e) =>
                      setQuestionPrompts((prev) => ({ ...prev, [topic.id]: e.target.value }))
                    }
                  />
                  <div className="flex gap-1.5">
                    <div className="flex-1">
                      <Input
                        placeholder="Expected answer…"
                        value={questionAnswers[topic.id] ?? ''}
                        onChange={(e) =>
                          setQuestionAnswers((prev) => ({ ...prev, [topic.id]: e.target.value }))
                        }
                      />
                    </div>
                    <Button
                      size="sm"
                      variant="secondary"
                      icon={<Plus className="w-3.5 h-3.5" />}
                      disabled={!(questionPrompts[topic.id] ?? '').trim()}
                      onClick={() => {
                        const prompt = (questionPrompts[topic.id] ?? '').trim();
                        const answer = (questionAnswers[topic.id] ?? '').trim();
                        if (!prompt) return;
                        patchTopic(track, moduleId, topic.id, (tp) => ({
                          ...tp,
                          practiceQuestions: [
                            ...tp.practiceQuestions,
                            { id: generateId(), prompt, answer, difficulty: 'medium' },
                          ],
                        }));
                        setQuestionPrompts((prev) => ({ ...prev, [topic.id]: '' }));
                        setQuestionAnswers((prev) => ({ ...prev, [topic.id]: '' }));
                      }}
                    >
                      Add Q&amp;A
                    </Button>
                  </div>
                </div>
              </div>

              {/* Recall Confidence Rating */}
              <div className="border-t border-[var(--border-subtle)] pt-2.5 space-y-2">
                <Textarea
                  rows={1}
                  placeholder="Optional recall reflection notes…"
                  value={recallNotes[topic.id] ?? ''}
                  onChange={(e) =>
                    setRecallNotes((prev) => ({ ...prev, [topic.id]: e.target.value }))
                  }
                />
                <div className="flex flex-wrap items-center gap-1.5 text-xs">
                  <span className="text-[var(--text-muted)] mr-1">Log Recall Confidence:</span>
                  {([1, 2, 3, 4, 5] as const).map((score) => (
                    <Button
                      key={score}
                      size="xs"
                      variant={score >= 4 ? 'secondary' : score <= 2 ? 'outline' : 'ghost'}
                      onClick={() => recordRecallAttempt(track, moduleId, topic, score)}
                    >
                      {score}/5
                    </Button>
                  ))}
                </div>
              </div>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
