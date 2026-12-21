import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { BookOpen, Plus, Trash2 } from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Dialog } from '@/components/ui/Dialog';
import { Input, NativeSelect, Textarea } from '@/components/ui/Input';
import { Checkbox } from '@/components/ui/Primitives';
import { SpatialSurface } from '@/components/ui/SpatialSurface';
import {
  InlineMetric,
  MinimalEmptyState,
  PageHeader,
} from '@/components/ui/WorkspacePrimitives';
import {
  useWorkspaceMutation,
  useWorkspacePreferences,
  useWorkspaceSnapshot,
} from '@/hooks/useWorkspaceData';
import { useQuery } from '@tanstack/react-query';
import { request } from '@/services/workspaceApi';
import type { LearningTopic } from '@/types/domain';
import { serverMode, workspaceService } from '@/services/workspace';
import { useUIStore } from '@/stores/useUIStore';
import type { CompetencyLevel, LearningTrack } from '@/types/domain';
import { formatTimestamp, getTodayDateKey } from '@/utils/dates';
import { COMPETENCY_LABELS, calculateTrackProgress } from '@/utils/progress';
import { generateId } from '@/utils/uuid';

type Topic = LearningTopic & {version: number};
type Outline = LearningTrack & ReturnType<typeof calculateTrackProgress> & {version: number};
const pageSize = 25;
const progress = (track: LearningTrack) => serverMode ? track as Outline : calculateTrackProgress(track);

export function LearningOSPage() {
  const { data: snapshot, refetch } = useWorkspaceSnapshot();
  const { data: prefs } = useWorkspacePreferences();
  const pushToast = useUIStore((s) => s.pushToast);

  const [params] = useSearchParams();
  const [selectedTrackId, setSelectedTrackId] = useState<string>(params.get('track') ?? '');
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

  const tz = prefs?.timezone ?? 'Asia/Kolkata';
  const df = prefs?.dateFormat ?? 'DD MMM YYYY';
  const tracks = (snapshot?.learningTracks ?? []).filter(t => !t.deletedAt && !t.archivedAt);
  const [moduleId, setModuleId] = useState('');
  const [offset, setOffset] = useState(0);
  const [search, setSearch] = useState('');
  const [followLink, setFollowLink] = useState(true);
  const topicId = followLink ? params.get('topic') : null;
  const linked = useQuery({
    queryKey: ['server', 'topic', topicId],
    enabled: serverMode && !!topicId, gcTime: 0, retry: false,
    queryFn: ({signal}) => request<Topic>('learning/topics/' + encodeURIComponent(topicId!), {signal}),
  });
  const outline = tracks.find(t => t.id === (linked.data?.trackId ?? selectedTrackId)) ??
    (topicId ? tracks.find(t => t.modules.some(m => m.topics.some(topic => topic.id === topicId))) : undefined) ?? tracks[0];
  const version = (outline as Outline | undefined)?.version;
  const selected = moduleId || outline?.modules[0]?.id;
  const filter: Record<string,string> = search.trim() ? {search: search.trim()} : {moduleId: selected ?? ''};
  const page = useQuery({
    queryKey: ['server', 'topics', outline?.id, version, filter, offset],
    enabled: serverMode && !!selected && !topicId,
    retry: false, gcTime: 0,
    queryFn: ({signal}) => {
      const query = new URLSearchParams({...filter, limit:String(pageSize), offset:String(offset), trackVersion:String(version)});
      return request<{items:Topic[]; total:number}>('learning/tracks/' + outline!.id + '/topics?' + query, {signal});
    },
  });
  const visible = topicId ? (linked.data ? [linked.data] : []) : page.data?.items ?? [];
  const activeTrack = !serverMode || !outline ? outline : {
    ...outline, modules: outline.modules.map(m => ({...m, topics: visible.filter(t => t.moduleId === m.id)})),
  };
  function browse(module = '', term = '') {
    setFollowLink(false);
    setModuleId(module);
    setSearch(term);
    setOffset(0);
  }
  const change = useWorkspaceMutation(({path, body, version, create}: {
    path:string; body:object; version?:number; create?:boolean;
  }) => request('learning/' + path, {method:create ? 'POST' : 'PATCH', version, body}));

  if (!snapshot) return null;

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
    browse();
    setSelectedTrackId(created.id);
    setNewTrackName('');
    setNewTrackDesc('');
    setNewTrackObj('');
    setTrackModalOpen(false);
    pushToast({ title: `Created track "${created.name}"`, variant: 'success' });
  };

  const addModule = () => {
    if (!activeTrack || !newModuleTitle.trim()) return;
    if (serverMode) {
      change.mutate({path:'tracks/' + activeTrack.id + '/modules', create:true, version,
        body:{title:newModuleTitle.trim()}}, {onSuccess:() => setNewModuleTitle('')});
      return;
    }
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
    if (serverMode) {
      change.mutate({path:'tracks/' + activeTrack.id + '/modules/' + moduleId + '/topics', create:true,
        body:{title, nextRevisionDate:getTodayDateKey(tz), revisionIntervalDays:prefs?.revisionIntervalsDays[0] ?? 1}},
        {onSuccess:() => { browse(moduleId); setTopicInputs(prev => ({...prev, [moduleId]:''})); }});
      return;
    }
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
    if (serverMode) {
      const topic = visible.find(t => t.id === topicId);
      if (!topic) return;
      const activity = patch.activities?.find(a => topic.activities.some(old => old.id === a.id && old.completed !== a.completed));
      change.mutate({path:'topics/' + topicId + (activity ? '/activities/' + activity.id : ''),
        version:topic.version, body:activity ? {completed:activity.completed} : patch});
      return;
    }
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
    <div className="space-y-6">
      <PageHeader
        title="Learning OS"
        actions={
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
        }
      />

      {/* Spatial Track Selector Tabs */}
      {tracks.length > 0 && (
        <SpatialSurface level="panel" className="p-2 flex flex-wrap gap-1.5">
          {tracks.map((tr) => {
            const tp = progress(tr);
            const active = activeTrack?.id === tr.id;
            return (
              <button
                key={tr.id}
                type="button"
                onClick={() => { browse(); setSelectedTrackId(tr.id); }}
                className={`rounded-[var(--radius-md)] px-3 py-1.5 text-left text-xs cursor-pointer transition-all ${
                  active
                    ? 'bg-[var(--bg-active)] text-[var(--text-primary)] font-medium shadow-[var(--shadow-sm)] border border-[var(--border-focus)]/40'
                    : 'text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] border border-transparent'
                }`}
              >
                <span>{tr.name}{serverMode && ' · ' + tp.completedTopics + ' / ' + tp.totalTopics + ' topics complete'}</span>
                <span className="ml-2 font-mono text-[10.5px] tabular-nums text-[var(--text-muted)]">
                  {tp.completionPct}% · L{tp.averageCompetency}
                </span>
              </button>
            );
          })}
        </SpatialSurface>
      )}

      {!activeTrack ? (
        <SpatialSurface level="workspace" className="p-6">
          <MinimalEmptyState
            title="No learning tracks created."
            description="Create your own learning track to organize modules, topics, study sessions, and competency levels."
            action={
              <Button size="sm" variant="primary" onClick={() => setTrackModalOpen(true)}>
                Create learning track
              </Button>
            }
          />
        </SpatialSurface>
      ) : (
        <div className="space-y-5">
          {/* Open Track Overview Header */}
          <SpatialSurface level="panel" className="p-5 space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-2">
              <div>
                <h2 className="text-[19px] font-semibold text-[var(--text-primary)] tracking-tight">
                  {activeTrack.name}
                </h2>
                {(activeTrack.objective || activeTrack.description) && (
                  <p className="text-xs text-[var(--text-secondary)] mt-1 leading-relaxed">
                    {activeTrack.objective || activeTrack.description}
                  </p>
                )}
              </div>
              <div className="flex items-center gap-3">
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
              const tp = progress(activeTrack);
              return (
                <div className="space-y-3 border-t border-[var(--border-subtle)] pt-3">
                  <div className="flex flex-wrap items-center gap-x-8 gap-y-2">
                    <InlineMetric
                      label="Topic Completion"
                      value={`${tp.completedTopics}/${tp.totalTopics} (${tp.completionPct}%)`}
                    />
                    <InlineMetric
                      label="Avg Competency"
                      value={`L${tp.averageCompetency} / 5`}
                    />
                    <InlineMetric
                      label="Independent Mastery (L4+)"
                      value={tp.masteredTopics}
                    />
                  </div>
                  <div className="h-1.5 rounded-full bg-[var(--bg-surface)] overflow-hidden">
                    <div
                      className="h-full bg-gradient-to-r from-[var(--accent-primary)] to-[var(--accent-cyan)] transition-all"
                      style={{ width: `${tp.completionPct}%` }}
                    />
                  </div>
                </div>
              );
            })()}
          </SpatialSurface>

          {serverMode && (
            <SpatialSurface level="panel" className="p-3 flex flex-wrap items-center gap-3 text-xs">
              <Input aria-label="Search track topics" placeholder="Search all modules" maxLength={200}
                value={search} onChange={e => browse('', e.target.value)} />
              {(page.isError || linked.isError) && <p role="alert">Topics unavailable or changed.
                <button onClick={async () => { await refetch(); await (topicId ? linked : page).refetch(); }}>Refresh</button>
              </p>}
              {topicId ? <Button onClick={() => browse(linked.data?.moduleId)}>Back to module</Button> :
                page.data && <>
                  <Button disabled={!offset} onClick={() => setOffset(offset-pageSize)}>Previous topics</Button>
                  <span className="font-mono tabular-nums text-[var(--text-muted)]">{page.data.total ? offset+1 : 0}–{offset+visible.length} of {page.data.total}</span>
                  <Button disabled={offset+pageSize >= page.data.total} onClick={() => setOffset(offset+pageSize)}>Next topics</Button>
                </>}
            </SpatialSurface>
          )}
          {/* Spatial Curriculum Modules & Topics */}
          <div className="space-y-4">
            {activeTrack.modules.map((mod) => (
              <SpatialSurface key={mod.id} level="workspace" className="p-4 space-y-3">
                <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-2">
                  <div>
                    <h3 className="text-[14.5px] font-semibold text-[var(--text-primary)]">{mod.title}</h3>
                    {mod.description && (
                      <p className="text-xs text-[var(--text-muted)]">{mod.description}</p>
                    )}
                  </div>
                  <span className="font-mono text-[11px] tabular-nums text-[var(--text-muted)]">
                    {serverMode ? <Button size="xs" onClick={() => browse(mod.id)}>View topics in {mod.title}</Button>
                      : mod.topics.length + ' topics'}
                  </span>
                </div>

                <div className="divide-y divide-[var(--border-subtle)]">
                  {mod.topics.map((topic) => (
                    <div key={topic.id} className="py-2.5 space-y-2">
                      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                        <Checkbox
                          checked={topic.completed}
                          onCheckedChange={(checked) =>
                            updateTopic(mod.id, topic.id, { completed: checked })
                          }
                          label={topic.title}
                        />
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

                      {topic.description && (
                        <p className="text-xs text-[var(--text-secondary)] pl-6">{topic.description}</p>
                      )}

                      {topic.activities.length > 0 && (
                        <div className="ml-6 pl-3 border-l border-[var(--border-subtle)] space-y-1">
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
                    placeholder="+ Add topic to this module…"
                    className="h-8 flex-1 rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 text-xs text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:border-[var(--border-focus)] focus:outline-none"
                  />
                  <Button size="xs" variant="ghost" onClick={() => addTopic(mod.id)}>
                    Add Topic
                  </Button>
                </div>
              </SpatialSurface>
            ))}
          </div>

          {/* Add Module bar */}
          <SpatialSurface level="panel" className="p-3 flex items-center gap-2">
            <Input
              placeholder="+ New module title…"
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
          </SpatialSurface>

          {/* Learning Sessions History */}
          <SpatialSurface level="workspace" className="p-4 space-y-3">
            <h3 className="text-[11px] font-medium uppercase tracking-[0.06em] text-[var(--text-muted)]">
              Learning Sessions ({trackSessions.length})
            </h3>
            {trackSessions.length === 0 ? (
              <p className="text-xs text-[var(--text-muted)] py-1">
                No study sessions logged for this track yet.
              </p>
            ) : (
              <div className="divide-y divide-[var(--border-subtle)]">
                {trackSessions.map((sess) => (
                  <div key={sess.id} className="py-3 text-xs space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="font-medium text-[var(--text-primary)]">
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
          </SpatialSurface>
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
