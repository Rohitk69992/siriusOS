import type { WorkspaceSnapshot } from '@/types/domain';

export const DEMO_CLEANUP_VERSION = 1;

/**
 * Verified deterministic identifiers created exclusively by earlier Phase 1 demonstration seeding.
 * Used alongside explicit `isDemo: true` provenance metadata so genuine user records are never deleted
 * even if a user-created item happens to share a similar title.
 */
export const VERIFIED_DEMO_SEED_IDS = new Set<string>([
  'demo-col-ai',
  'demo-col-transformers',
  'demo-col-swe',
  'demo-col-academic',
  'demo-tag-transformers',
  'demo-tag-attention',
  'demo-tag-python',
  'demo-tag-typescript',
  'demo-tag-architecture',
  'demo-tag-algorithms',
  'demo-inbox-1',
  'demo-inbox-2',
  'demo-res-karpathy-gpt',
  'demo-res-attention-paper',
  'demo-res-nanogpt',
  'demo-res-local-first',
  'demo-res-react-docs',
  'demo-note-transformer',
  'demo-note-attention-math',
  'demo-note-sirius-arch',
  'demo-note-dsa-patterns',
  'demo-att-attention-brief',
  'demo-proj-siriusos',
  'demo-proj-transformer-lab',
  'demo-task-1',
  'demo-task-2',
  'demo-task-3',
  'demo-task-4',
  'demo-task-5',
  'demo-track-genai',
  'demo-track-dsa',
  'demo-track-python',
  'demo-topic-self-attention',
  'demo-topic-kv-cache',
  'demo-topic-dijkstra',
  'demo-topic-generators',
  'demo-ls-1',
  'demo-goal-yearly',
  'demo-goal-quarter',
  'demo-goal-weekly',
  'demo-cal-1',
  'demo-cal-2',
  'demo-focus-1',
  'demo-focus-2',
  'demo-db-coding',
  'demo-db-papers',
  'demo-actv-1',
  'demo-actv-2',
  'demo-actv-3',
  'demo-sv-1',
]);

export interface DemoCleanupResult {
  cleanedSnapshot: WorkspaceSnapshot;
  removedCount: number;
  removedAttachmentIds: string[];
  orphanedLinksRemovedCount: number;
}

export interface AmbiguousDemoCandidate {
  entityType: string;
  id: string;
  title: string;
  reason: string;
}

function isProvenDemoRecord(record: { id: string; isDemo?: boolean }): boolean {
  return record.isDemo === true || VERIFIED_DEMO_SEED_IDS.has(record.id);
}

/**
 * Safely strips verified seeded demonstration records from an existing IndexedDB snapshot
 * in two passes:
 * 1. Collect all proven demo record IDs across every entity collection.
 * 2. Keep surviving user records and scrub orphaned relationship pointers targeting removed demo IDs.
 */
export function performSafeDemoCleanup(snapshot: WorkspaceSnapshot): DemoCleanupResult {
  const removedIds = new Set<string>();
  const removedAttachmentIds: string[] = [];

  const collectDemoIds = <T extends { id: string; isDemo?: boolean }>(items: T[]) => {
    for (const item of items) {
      if (isProvenDemoRecord(item)) {
        removedIds.add(item.id);
      }
    }
  };

  collectDemoIds(snapshot.inbox);
  collectDemoIds(snapshot.resources);
  collectDemoIds(snapshot.collections);
  collectDemoIds(snapshot.tags);
  collectDemoIds(snapshot.notes);
  collectDemoIds(snapshot.attachments);
  collectDemoIds(snapshot.tasks);
  collectDemoIds(snapshot.projects);
  collectDemoIds(snapshot.learningTracks);
  collectDemoIds(snapshot.learningSessions);
  collectDemoIds(snapshot.goals);
  collectDemoIds(snapshot.calendarEvents);
  collectDemoIds(snapshot.focusSessions);
  collectDemoIds(snapshot.databases);

  for (const att of snapshot.attachments) {
    if (removedIds.has(att.id)) {
      removedAttachmentIds.push(att.id);
    }
  }

  for (const track of snapshot.learningTracks) {
    if (removedIds.has(track.id)) {
      for (const mod of track.modules) {
        for (const topic of mod.topics) {
          removedIds.add(topic.id);
        }
      }
    }
  }

  let orphanedLinksRemovedCount = 0;
  const filterIds = (ids: string[]): string[] => {
    const next = ids.filter((id) => !removedIds.has(id));
    orphanedLinksRemovedCount += ids.length - next.length;
    return next;
  };
  const clearId = (id: string | null | undefined): string | null => {
    if (id && removedIds.has(id)) {
      orphanedLinksRemovedCount += 1;
      return null;
    }
    return id ?? null;
  };

  const keepUser = <T extends { id: string }>(items: T[]): T[] =>
    items.filter((item) => !removedIds.has(item.id));

  const inbox = keepUser(snapshot.inbox).map((item) => ({
    ...item,
    attachmentId: clearId(item.attachmentId),
    convertedTo:
      item.convertedTo && removedIds.has(item.convertedTo.id) ? null : item.convertedTo,
  }));

  const collections = keepUser(snapshot.collections).map((c) => ({
    ...c,
    parentId: clearId(c.parentId),
  }));

  const tags = keepUser(snapshot.tags);

  const attachments = keepUser(snapshot.attachments).map((a) => ({
    ...a,
    collectionId: clearId(a.collectionId),
    tagIds: filterIds(a.tagIds),
  }));

  const resources = keepUser(snapshot.resources).map((r) => ({
    ...r,
    collectionId: clearId(r.collectionId),
    tagIds: filterIds(r.tagIds),
    relatedNoteIds: filterIds(r.relatedNoteIds),
    relatedTaskIds: filterIds(r.relatedTaskIds),
    relatedProjectIds: filterIds(r.relatedProjectIds),
    relatedTopicIds: filterIds(r.relatedTopicIds),
    attachmentIds: filterIds(r.attachmentIds),
  }));

  const notes = keepUser(snapshot.notes).map((n) => ({
    ...n,
    parentId: clearId(n.parentId),
    collectionId: clearId(n.collectionId),
    tagIds: filterIds(n.tagIds),
    linkedNoteIds: filterIds(n.linkedNoteIds),
    linkedResourceIds: filterIds(n.linkedResourceIds),
    linkedProjectIds: filterIds(n.linkedProjectIds),
    linkedTopicIds: filterIds(n.linkedTopicIds),
    attachmentIds: filterIds(n.attachmentIds),
  }));

  const tasks = keepUser(snapshot.tasks).map((t) => ({
    ...t,
    dependencyIds: filterIds(t.dependencyIds),
    projectId: clearId(t.projectId),
    goalId: clearId(t.goalId),
    learningTopicId: clearId(t.learningTopicId),
    resourceIds: filterIds(t.resourceIds),
    noteIds: filterIds(t.noteIds),
    tagIds: filterIds(t.tagIds),
  }));

  const projects = keepUser(snapshot.projects).map((p) => ({
    ...p,
    resourceIds: filterIds(p.resourceIds),
    noteIds: filterIds(p.noteIds),
    attachmentIds: filterIds(p.attachmentIds),
  }));

  const learningTracks = keepUser(snapshot.learningTracks).map((tr) => ({
    ...tr,
    prerequisiteTrackIds: filterIds(tr.prerequisiteTrackIds),
    resourceIds: filterIds(tr.resourceIds),
    noteIds: filterIds(tr.noteIds),
    modules: tr.modules.map((m) => ({
      ...m,
      topics: m.topics.map((tp) => ({
        ...tp,
        resourceIds: filterIds(tp.resourceIds),
        noteIds: filterIds(tp.noteIds),
      })),
    })),
  }));

  const learningSessions = keepUser(snapshot.learningSessions).filter(
    (ls) => !removedIds.has(ls.trackId) && !removedIds.has(ls.topicId),
  );

  const goals = keepUser(snapshot.goals).map((g) => ({
    ...g,
    parentGoalId: clearId(g.parentGoalId),
    projectIds: filterIds(g.projectIds),
    trackIds: filterIds(g.trackIds),
  }));

  const calendarEvents = keepUser(snapshot.calendarEvents).map((ev) => ({
    ...ev,
    linkedEntity:
      ev.linkedEntity && removedIds.has(ev.linkedEntity.id) ? null : ev.linkedEntity,
  }));

  const focusSessions = keepUser(snapshot.focusSessions).map((fs) => ({
    ...fs,
    taskId: clearId(fs.taskId),
    topicId: clearId(fs.topicId),
  }));

  const databases = keepUser(snapshot.databases);

  const activities = snapshot.activities.filter(
    (act) => !isProvenDemoRecord(act) && !removedIds.has(act.entityId),
  );
  const removedActivityCount = snapshot.activities.length - activities.length;

  const savedViews = snapshot.savedViews.filter((sv) => {
    if (VERIFIED_DEMO_SEED_IDS.has(sv.id)) {
      removedIds.add(sv.id);
      return false;
    }
    return true;
  });

  const cleanedSnapshot: WorkspaceSnapshot = {
    schemaVersion: snapshot.schemaVersion,
    inbox,
    resources,
    collections,
    tags,
    notes,
    attachments,
    tasks,
    projects,
    learningTracks,
    learningSessions,
    goals,
    calendarEvents,
    focusSessions,
    databases,
    activities,
    savedViews,
  };

  return {
    cleanedSnapshot,
    removedCount: removedIds.size + removedActivityCount,
    removedAttachmentIds,
    orphanedLinksRemovedCount,
  };
}

const AMBIGUOUS_DEMO_URLS = new Set([
  'https://youtube.com/watch?v=kCc8FmEb1nY',
  'https://arxiv.org/abs/1706.03762',
  'https://github.com/karpathy/nanoGPT',
  'https://inkandswitch.com/local-first',
  'https://react.dev/reference/react',
]);

export function findAmbiguousLegacyCandidates(
  snapshot: WorkspaceSnapshot,
): AmbiguousDemoCandidate[] {
  const candidates: AmbiguousDemoCandidate[] = [];
  for (const r of snapshot.resources) {
    if (!isProvenDemoRecord(r) && AMBIGUOUS_DEMO_URLS.has(r.normalizedUrl)) {
      candidates.push({
        entityType: 'resource',
        id: r.id,
        title: r.title,
        reason: 'Matches an unflagged reference URL without seed metadata',
      });
    }
  }
  return candidates;
}
