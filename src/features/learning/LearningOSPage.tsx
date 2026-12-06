import { useState } from 'react';
import { Link } from 'react-router-dom';
import { BookOpen, GraduationCap, Plus, Trash2 } from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { Dialog } from '@/components/ui/Dialog';
import { EmptyState } from '@/components/ui/Feedback';
import { Input, NativeSelect, Textarea } from '@/components/ui/Input';
import { Checkbox } from '@/components/ui/Primitives';
import {
  useWorkspaceMutation,
  useWorkspacePreferences,
  useWorkspaceSnapshot,
} from '@/hooks/useWorkspaceData';
import { workspaceService } from '@/services/mock/mockWorkspaceService';
import { useUIStore } from '@/stores/useUIStore';
import type { CompetencyLevel, LearningTrack } from '@/types/domain';
import { formatTimestamp, getTodayDateKey } from '@/utils/dates';
import { COMPETENCY_LABELS, calculateTrackProgress } from '@/utils/progress';
import { generateId } from '@/utils/uuid';

export function LearningOSPage() {
  const { data: snapshot } = useWorkspaceSnapshot();
  const { data: prefs } = useWorkspacePreferences();
  const pushToast = useUIStore((s) => s.pushToast);

  const [selectedTrackId, setSelectedTrackId] = useState<string>('');
  const [trackModalOpen, setTrackModalOpen] = useState(false);
  const [newTrackName, setNewTrackName] = useState('');
  const [newTrackDesc, setNewTrackDesc] = useState('');
  const [newTrackObj, setNewTrackObj] = useState('');

  const [newModuleTitle, setNewModuleTitle] = useState('');
  const [topicInputs, setTopicInputs] = useState<Record<string, string>>({});

  const [sessionModalOpen, setSessionModalOpen] = useState(false);
  const [sessTopicId, setSessTopicId] = useState('');
  const [sessDuration, setSessDuration] = useState('45');
  const [sessObjective, setSessObjective] = useState('');
  const [sessSummary, setSessSummary] = useState('');
  const [sessUnderstood, setSessUnderstood] = useState('');
  const [sessDoubts, setSessDoubts] = useState('');
  const [sessNextAction, setSessNextAction] = useState('');

  const createTrack = useWorkspaceMutation(
    (p: Parameters<typeof workspaceService.createLearningTrack>[0]) =>
      workspaceService.createLearningTrack(p),
  );
  const updateTrack = useWorkspaceMutation(
    ({ id, patch }: { id: string; patch: Partial<LearningTrack> }) =>
      workspaceService.updateLearningTrack(id, patch),
  );
  const deleteTrack = useWorkspaceMutation((id: string) =>
    workspaceService.softDeleteLearningTrack(id),
  );
  const createSession = useWorkspaceMutation(
    (p: Parameters<typeof workspaceService.createLearningSession>[0]) =>
      workspaceService.createLearningSession(p),
  );

  if (!snapshot) return null;

  const tz = prefs?.timezone ?? 'Asia/Kolkata';
  const df = prefs?.dateFormat ?? 'DD MMM YYYY';
  const tracks = snapshot.learningTracks.filter((t) => !t.deletedAt && !t.archivedAt);
  const activeTrack = tracks.find((t) => t.id === selectedTrackId) ?? tracks[0];

  const handleCreateTrack = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newTrackName.trim()) return;
    const created = await createTrack.mutateAsync({
      name: newTrackName.trim(),
      description: newTrackDesc.trim(),
      objective: newTrackObj.trim(),
      targetDate: null,
      prerequisiteTrackIds: [],
      modules: [
        {
          id: generateId(),
          title: 'Module 1: Foundations',
          description: 'Core concepts and mental models',
          sortOrder: 0,
          topics: [],
        },
      ],
      resourceIds: [],
      noteIds: [],
      favorite: false,
    });
    setSelectedTrackId(created.id);
    setNewTrackName('');
    setNewTrackDesc('');
    setNewTrackObj('');
    setTrackModalOpen(false);
    pushToast({ title: `Created track "${created.name}"`, variant: 'success' });
  };

  const addModule = () => {
    if (!activeTrack || !newModuleTitle.trim()) return;
    updateTrack.mutate({
      id: activeTrack.id,
      patch: {
        modules: [
          ...activeTrack.modules,
          {
            id: generateId(),
            title: newModuleTitle.trim(),
            description: '',
            sortOrder: activeTrack.modules.length,
            topics: [],
          },
        ],
      },
    });
    setNewModuleTitle('');
  };

  const addTopic = (moduleId: string) => {
    if (!activeTrack) return;
    const title = (topicInputs[moduleId] ?? '').trim();
    if (!title) return;
    updateTrack.mutate({
      id: activeTrack.id,
      patch: {
        modules: activeTrack.modules.map((m) =>
          m.id === moduleId
            ? {
                ...m,
                topics: [
                  ...m.topics,
                  {
                    id: generateId(),
                    trackId: activeTrack.id,
                    moduleId,
                    title,
                    description: '',
                    completed: false,
                    competencyLevel: 0,
                    resourceIds: [],
                    noteIds: [],
                    activities: [],
                    nextRevisionDate: getTodayDateKey(tz),
                    revisionIntervalDays: prefs?.revisionIntervalsDays[0] ?? 1,
                    practiceQuestions: [],
                    revisionHistory: [],
                  },
                ],
              }
            : m,
        ),
      },
    });
    setTopicInputs((prev) => ({ ...prev, [moduleId]: '' }));
  };

  const updateTopic = (
    moduleId: string,
    topicId: string,
    patch: Partial<LearningTrack['modules'][number]['topics'][number]>,
  ) => {
    if (!activeTrack) return;
    updateTrack.mutate({
      id: activeTrack.id,
      patch: {
        modules: activeTrack.modules.map((m) =>
          m.id === moduleId
            ? {
                ...m,
                topics: m.topics.map((tp) => (tp.id === topicId ? { ...tp, ...patch } : tp)),
              }
            : m,
        ),
      },
    });
  };

  const trackSessions = activeTrack
    ? snapshot.learningSessions.filter((s) => s.trackId === activeTrack.id)
    : [];

  return (
    <div className="space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-[var(--border-subtle)] pb-3">
        <div>
          <h1 className="text-[24px] font-semibold text-[var(--text-primary)] flex items-center gap-2">
            <GraduationCap className="w-5 h-5 text-[var(--accent-primary)]" />
            Learning OS
          </h1>
          <p className="text-xs text-[var(--text-secondary)]">
            Track → Module → Topic → Activity. Completion and Competency Level (0–5) are tracked independently.
          </p>
        </div>

        <div className="flex items-center gap-2">
          {activeTrack && (
            <Button
              size="sm"
              variant="secondary"
              icon={<BookOpen className="w-3.5 h-3.5" />}
              onClick={() => {
                const firstTopic = activeTrack.modules.flatMap((m) => m.topics)[0];
                setSessTopicId(firstTopic?.id ?? '');
                setSessionModalOpen(true);
              }}
            >
              Log Learning Session
            </Button>
          )}
          <Button
            size="sm"
            variant="primary"
            icon={<Plus className="w-3.5 h-3.5" />}
            onClick={() => setTrackModalOpen(true)}
          >
            New Track
          </Button>
        </div>
      </div>

      {/* Track selector */}
      <div className="flex flex-wrap gap-2">
        {tracks.map((tr) => {
          const tp = calculateTrackProgress(tr);
          const active = activeTrack?.id === tr.id;
          return (
            <button
              key={tr.id}
              type="button"
              onClick={() => setSelectedTrackId(tr.id)}
              className={`rounded-[7px] border px-3 py-1.5 text-left text-xs cursor-pointer transition-colors ${
                active
                  ? 'bg-[var(--accent-soft)] border-[var(--accent-border)] text-[var(--text-primary)]'
                  : 'bg-[var(--bg-surface)] border-[var(--border-primary)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
              }`}
            >
              <div className="font-semibold">{tr.name}</div>
              <div className="font-mono text-[10.5px] text-[var(--text-muted)]">
                {tp.completionPct}% complete · Avg L{tp.averageCompetency}
              </div>
            </button>
          );
        })}
      </div>

      {!activeTrack ? (
        <EmptyState
          icon={<GraduationCap className="w-5 h-5" />}
          title="No learning tracks created."
          description="Create your own learning track to organize modules, topics, study sessions, and competency levels."
          action={
            <Button size="sm" variant="primary" onClick={() => setTrackModalOpen(true)}>
              Create learning track
            </Button>
          }
        />
      ) : (
        <div className="space-y-4">
          <Card className="space-y-3">
            <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-2">
              <div>
                <h2 className="text-[17px] font-semibold text-[var(--text-primary)]">
                  {activeTrack.name}
                </h2>
                <p className="text-xs text-[var(--text-secondary)] mt-0.5">
                  {activeTrack.objective || activeTrack.description}
                </p>
              </div>
              <div className="flex items-center gap-2">
                <Link
                  to="/learning/skills"
                  className="text-xs text-[var(--accent-primary)] hover:underline"
                >
                  Skills Matrix →
                </Link>
                <Button
                  size="xs"
                  variant="ghost"
                  aria-label={`Delete ${activeTrack.name}`}
                  icon={<Trash2 className="w-3.5 h-3.5 text-[var(--status-error)]" />}
                  onClick={() => deleteTrack.mutate(activeTrack.id)}
                />
              </div>
            </div>

            {(() => {
              const tp = calculateTrackProgress(activeTrack);
              return (
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 text-xs pt-2 border-t border-[var(--border-subtle)]">
                  <div className="rounded bg-[var(--bg-subtle)] px-3 py-2">
                    <span className="text-[var(--text-muted)]">Topic Completion:</span>{' '}
                    <span className="font-mono font-semibold text-[var(--text-primary)]">
                      {tp.completedTopics}/{tp.totalTopics} ({tp.completionPct}%)
                    </span>
                  </div>
                  <div className="rounded bg-[var(--bg-subtle)] px-3 py-2">
                    <span className="text-[var(--text-muted)]">Avg Competency:</span>{' '}
                    <span className="font-mono font-semibold text-[var(--accent-primary)]">
                      Level {tp.averageCompetency} / 5
                    </span>
                  </div>
                  <div className="rounded bg-[var(--bg-subtle)] px-3 py-2">
                    <span className="text-[var(--text-muted)]">Independent Mastery (L4+):</span>{' '}
                    <span className="font-mono font-semibold text-[var(--status-success)]">
                      {tp.masteredTopics} topics
                    </span>
                  </div>
                </div>
              );
            })()}
          </Card>

          {/* Modules & Topics */}
          {activeTrack.modules.map((mod) => (
            <Card key={mod.id} className="space-y-3">
              <div className="flex items-center justify-between">
                <div>
                  <h3 className="text-sm font-semibold text-[var(--text-primary)]">{mod.title}</h3>
                  {mod.description && (
                    <p className="text-xs text-[var(--text-muted)]">{mod.description}</p>
                  )}
                </div>
                <Badge>{mod.topics.length} topics</Badge>
              </div>

              <div className="space-y-2">
                {mod.topics.map((topic) => (
                  <div
                    key={topic.id}
                    className="rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] p-3 space-y-2"
                  >
                    <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                      <Checkbox
                        checked={topic.completed}
                        onCheckedChange={(checked) =>
                          updateTopic(mod.id, topic.id, { completed: checked })
                        }
                        label={topic.title}
                      />
                      <div className="flex items-center gap-2">
                        <NativeSelect
                          aria-label={`Competency level for ${topic.title}`}
                          value={String(topic.competencyLevel)}
                          onChange={(e) =>
                            updateTopic(mod.id, topic.id, {
                              competencyLevel: Number(e.target.value) as CompetencyLevel,
                            })
                          }
                        >
                          {[0, 1, 2, 3, 4, 5].map((lvl) => (
                            <option key={lvl} value={lvl}>
                              {COMPETENCY_LABELS[lvl]}
                            </option>
                          ))}
                        </NativeSelect>
                      </div>
                    </div>

                    {topic.description && (
                      <p className="text-xs text-[var(--text-secondary)]">{topic.description}</p>
                    )}

                    {topic.activities.length > 0 && (
                      <div className="pl-4 border-l border-[var(--border-primary)] space-y-1">
                        {topic.activities.map((act) => (
                          <div key={act.id} className="flex items-center gap-2 text-xs">
                            <Checkbox
                              checked={act.completed}
                              onCheckedChange={(checked) =>
                                updateTopic(mod.id, topic.id, {
                                  activities: topic.activities.map((a) =>
                                    a.id === act.id ? { ...a, completed: checked } : a,
                                  ),
                                })
                              }
                              label={`${act.title} (${act.kind})`}
                            />
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </div>

              <div className="flex items-center gap-2 pt-1">
                <input
                  type="text"
                  value={topicInputs[mod.id] ?? ''}
                  onChange={(e) =>
                    setTopicInputs((prev) => ({ ...prev, [mod.id]: e.target.value }))
                  }
                  placeholder="Add topic to this module…"
                  className="h-8 flex-1 rounded-[6px] border border-[var(--border-primary)] bg-[var(--bg-app)] px-2.5 text-xs text-[var(--text-primary)]"
                />
                <Button size="xs" variant="secondary" onClick={() => addTopic(mod.id)}>
                  Add Topic
                </Button>
              </div>
            </Card>
          ))}

          {/* Add Module bar */}
          <div className="flex items-center gap-2">
            <Input
              placeholder="New module title…"
              value={newModuleTitle}
              onChange={(e) => setNewModuleTitle(e.target.value)}
            />
            <Button
              size="sm"
              variant="secondary"
              disabled={!newModuleTitle.trim()}
              onClick={addModule}
            >
              Add Module
            </Button>
          </div>

          {/* Learning Sessions History */}
          <Card className="space-y-3">
            <h3 className="text-sm font-semibold">
              Learning Sessions ({trackSessions.length})
            </h3>
            {trackSessions.length === 0 ? (
              <p className="text-xs text-[var(--text-muted)]">
                No study sessions logged for this track yet.
              </p>
            ) : (
              <div className="space-y-2">
                {trackSessions.map((sess) => (
                  <div
                    key={sess.id}
                    className="rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] p-3 text-xs space-y-1"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-[var(--text-primary)]">
                        {sess.objective}
                      </span>
                      <Badge variant="accent">{sess.durationMinutes} min</Badge>
                    </div>
                    <div className="font-mono text-[11px] text-[var(--text-muted)]">
                      {formatTimestamp(sess.startTime, tz, df)}
                    </div>
                    {sess.understood && (
                      <p className="text-[var(--text-secondary)]">
                        <strong>Understood:</strong> {sess.understood}
                      </p>
                    )}
                    {sess.doubts && (
                      <p className="text-[var(--status-warning)]">
                        <strong>Doubts:</strong> {sess.doubts}
                      </p>
                    )}
                    {sess.nextAction && (
                      <p className="text-[var(--text-primary)]">
                        <strong>Next action:</strong> {sess.nextAction}
                      </p>
                    )}
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>
      )}

      {/* New Track Modal */}
      <Dialog open={trackModalOpen} onOpenChange={setTrackModalOpen} title="Create Learning Track" maxWidth="md">
        <form onSubmit={handleCreateTrack} className="space-y-3">
          <Input
            label="Track Name"
            placeholder="e.g., Distributed Systems or Linear Algebra"
            value={newTrackName}
            onChange={(e) => setNewTrackName(e.target.value)}
            required
            autoFocus
          />
          <Input
            label="Objective"
            value={newTrackObj}
            onChange={(e) => setNewTrackObj(e.target.value)}
          />
          <Textarea
            label="Description"
            rows={2}
            value={newTrackDesc}
            onChange={(e) => setNewTrackDesc(e.target.value)}
          />
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="ghost" onClick={() => setTrackModalOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary">
              Create Track
            </Button>
          </div>
        </form>
      </Dialog>

      {/* Log Learning Session Modal */}
      {activeTrack && (
        <Dialog
          open={sessionModalOpen}
          onOpenChange={setSessionModalOpen}
          title={`Log Learning Session — ${activeTrack.name}`}
          maxWidth="md"
        >
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              const mins = Math.max(5, Number(sessDuration) || 30);
              const end = new Date();
              const start = new Date(end.getTime() - mins * 60_000);
              await createSession.mutateAsync({
                trackId: activeTrack.id,
                topicId: sessTopicId,
                startTime: start.toISOString(),
                endTime: end.toISOString(),
                durationMinutes: mins,
                objective: sessObjective.trim() || 'Focused study session',
                summary: sessSummary.trim(),
                understood: sessUnderstood.trim(),
                doubts: sessDoubts.trim(),
                nextAction: sessNextAction.trim(),
              });
              setSessObjective('');
              setSessSummary('');
              setSessUnderstood('');
              setSessDoubts('');
              setSessNextAction('');
              setSessionModalOpen(false);
              pushToast({ title: 'Learning session logged', variant: 'success' });
            }}
            className="space-y-3"
          >
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              <NativeSelect
                label="Topic"
                value={sessTopicId}
                onChange={(e) => setSessTopicId(e.target.value)}
              >
                {activeTrack.modules.flatMap((m) =>
                  m.topics.map((tp) => (
                    <option key={tp.id} value={tp.id}>
                      {m.title} — {tp.title}
                    </option>
                  )),
                )}
              </NativeSelect>
              <Input
                label="Duration (minutes)"
                type="number"
                min={5}
                value={sessDuration}
                onChange={(e) => setSessDuration(e.target.value)}
              />
            </div>
            <Input
              label="Session Objective"
              value={sessObjective}
              onChange={(e) => setSessObjective(e.target.value)}
              required
            />
            <Textarea
              label="Personal Summary"
              rows={2}
              value={sessSummary}
              onChange={(e) => setSessSummary(e.target.value)}
            />
            <Input
              label="What Was Understood"
              value={sessUnderstood}
              onChange={(e) => setSessUnderstood(e.target.value)}
            />
            <Input
              label="Remaining Doubts"
              value={sessDoubts}
              onChange={(e) => setSessDoubts(e.target.value)}
            />
            <Input
              label="Next Learning Action"
              value={sessNextAction}
              onChange={(e) => setSessNextAction(e.target.value)}
            />
            <div className="flex justify-end gap-2 pt-2">
              <Button variant="ghost" onClick={() => setSessionModalOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" variant="primary">
                Save Session
              </Button>
            </div>
          </form>
        </Dialog>
      )}
    </div>
  );
}
