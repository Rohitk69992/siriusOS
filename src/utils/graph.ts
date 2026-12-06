import type { EntityType, WorkspaceSnapshot } from '@/types/domain';

export interface GraphNode {
  id: string;
  key: string; // `${entityType}:${id}`
  entityType: EntityType;
  label: string;
  route: string;
  degree: number;
}

export interface GraphEdge {
  id: string;
  source: string; // node key
  target: string; // node key
  relationLabel: string;
}

export interface BacklinkEntry {
  sourceType: EntityType;
  sourceId: string;
  sourceTitle: string;
  route: string;
  relationLabel: string;
}

function nodeKey(type: EntityType, id: string): string {
  return `${type}:${id}`;
}

/**
 * Extracts explicit wiki-link note IDs embedded in note HTML (`data-note-id="..."`).
 */
export function extractLinkedNoteIdsFromHtml(html: string): string[] {
  const ids = new Set<string>();
  const regex = /data-note-id="([^"]+)"/g;
  let match: RegExpExecArray | null;
  while ((match = regex.exec(html)) !== null) {
    if (match[1]) ids.add(match[1]);
  }
  return Array.from(ids);
}

/**
 * Builds the full knowledge graph strictly from persisted relationships,
 * excluding soft-deleted records so relationship integrity holds cleanly.
 */
export function buildKnowledgeGraph(snapshot: WorkspaceSnapshot): {
  nodes: GraphNode[];
  edges: GraphEdge[];
} {
  const nodeMap = new Map<string, GraphNode>();
  const edges: GraphEdge[] = [];
  const edgeKeys = new Set<string>();

  const registerNode = (type: EntityType, id: string, label: string, route: string) => {
    const key = nodeKey(type, id);
    if (!nodeMap.has(key)) {
      nodeMap.set(key, { id, key, entityType: type, label, route, degree: 0 });
    }
    return key;
  };

  const addEdge = (
    srcType: EntityType,
    srcId: string,
    tgtType: EntityType,
    tgtId: string,
    relationLabel: string,
  ) => {
    const sKey = nodeKey(srcType, srcId);
    const tKey = nodeKey(tgtType, tgtId);
    if (sKey === tKey || !nodeMap.has(sKey) || !nodeMap.has(tKey)) return;
    const dedupeKey = [sKey, tKey, relationLabel].join('->');
    if (edgeKeys.has(dedupeKey)) return;
    edgeKeys.add(dedupeKey);
    edges.push({ id: dedupeKey, source: sKey, target: tKey, relationLabel });
    nodeMap.get(sKey)!.degree += 1;
    nodeMap.get(tKey)!.degree += 1;
  };

  for (const n of snapshot.notes) {
    if (!n.deletedAt) registerNode('note', n.id, n.title || 'Untitled note', `/knowledge/notes/${n.id}`);
  }
  for (const r of snapshot.resources) {
    if (!r.deletedAt) registerNode('resource', r.id, r.title, `/knowledge/vault/${r.id}`);
  }
  for (const p of snapshot.projects) {
    if (!p.deletedAt) registerNode('project', p.id, p.name, `/execution/projects/${p.id}`);
  }
  for (const t of snapshot.tasks) {
    if (!t.deletedAt) registerNode('task', t.id, t.title, `/execution/tasks?task=${t.id}`);
  }
  for (const g of snapshot.goals) {
    if (!g.deletedAt) registerNode('goal', g.id, g.title, `/learning/goals?goal=${g.id}`);
  }
  for (const track of snapshot.learningTracks) {
    if (track.deletedAt) continue;
    for (const mod of track.modules) {
      for (const topic of mod.topics) {
        registerNode(
          'learning_topic',
          topic.id,
          topic.title,
          `/learning?track=${track.id}&topic=${topic.id}`,
        );
      }
    }
  }

  for (const n of snapshot.notes) {
    if (n.deletedAt) continue;
    const allNoteLinks = new Set([
      ...n.linkedNoteIds,
      ...extractLinkedNoteIdsFromHtml(n.contentHtml),
    ]);
    for (const targetNoteId of allNoteLinks) {
      addEdge('note', n.id, 'note', targetNoteId, 'references');
    }
    for (const resId of n.linkedResourceIds) {
      addEdge('note', n.id, 'resource', resId, 'cites');
    }
    for (const projId of n.linkedProjectIds) {
      addEdge('note', n.id, 'project', projId, 'documents');
    }
    for (const topicId of n.linkedTopicIds) {
      addEdge('note', n.id, 'learning_topic', topicId, 'explains');
    }
  }

  for (const r of snapshot.resources) {
    if (r.deletedAt) continue;
    for (const noteId of r.relatedNoteIds) addEdge('resource', r.id, 'note', noteId, 'linked note');
    for (const projId of r.relatedProjectIds) addEdge('resource', r.id, 'project', projId, 'supports');
    for (const topicId of r.relatedTopicIds) addEdge('resource', r.id, 'learning_topic', topicId, 'studies');
  }

  for (const t of snapshot.tasks) {
    if (t.deletedAt) continue;
    if (t.projectId) addEdge('task', t.id, 'project', t.projectId, 'belongs to');
    if (t.goalId) addEdge('task', t.id, 'goal', t.goalId, 'advances');
    if (t.learningTopicId) addEdge('task', t.id, 'learning_topic', t.learningTopicId, 'practices');
    for (const rId of t.resourceIds) addEdge('task', t.id, 'resource', rId, 'uses');
    for (const nId of t.noteIds) addEdge('task', t.id, 'note', nId, 'references');
  }

  for (const p of snapshot.projects) {
    if (p.deletedAt) continue;
    for (const rId of p.resourceIds) addEdge('project', p.id, 'resource', rId, 'uses');
    for (const nId of p.noteIds) addEdge('project', p.id, 'note', nId, 'documented by');
  }

  for (const track of snapshot.learningTracks) {
    if (track.deletedAt) continue;
    for (const mod of track.modules) {
      for (const topic of mod.topics) {
        for (const rId of topic.resourceIds) addEdge('learning_topic', topic.id, 'resource', rId, 'learns from');
        for (const nId of topic.noteIds) addEdge('learning_topic', topic.id, 'note', nId, 'noted in');
      }
    }
  }

  return { nodes: Array.from(nodeMap.values()), edges };
}

/**
 * Computes incoming and symmetric backlinks for any target record from live workspace data.
 */
export function getBacklinksForRecord(
  snapshot: WorkspaceSnapshot,
  targetType: EntityType,
  targetId: string,
): BacklinkEntry[] {
  const entries: BacklinkEntry[] = [];
  const seen = new Set<string>();

  const push = (
    sourceType: EntityType,
    sourceId: string,
    sourceTitle: string,
    route: string,
    relationLabel: string,
  ) => {
    if (sourceType === targetType && sourceId === targetId) return;
    const k = `${sourceType}:${sourceId}:${relationLabel}`;
    if (seen.has(k)) return;
    seen.add(k);
    entries.push({ sourceType, sourceId, sourceTitle, route, relationLabel });
  };

  for (const n of snapshot.notes) {
    if (n.deletedAt) continue;
    const htmlLinks = extractLinkedNoteIdsFromHtml(n.contentHtml);
    if (
      (targetType === 'note' && (n.linkedNoteIds.includes(targetId) || htmlLinks.includes(targetId))) ||
      (targetType === 'resource' && n.linkedResourceIds.includes(targetId)) ||
      (targetType === 'project' && n.linkedProjectIds.includes(targetId)) ||
      (targetType === 'learning_topic' && n.linkedTopicIds.includes(targetId)) ||
      (targetType === 'attachment' && n.attachmentIds.includes(targetId))
    ) {
      push('note', n.id, n.title || 'Untitled note', `/knowledge/notes/${n.id}`, 'Referenced in note');
    }
  }

  for (const r of snapshot.resources) {
    if (r.deletedAt) continue;
    if (
      (targetType === 'note' && r.relatedNoteIds.includes(targetId)) ||
      (targetType === 'project' && r.relatedProjectIds.includes(targetId)) ||
      (targetType === 'learning_topic' && r.relatedTopicIds.includes(targetId)) ||
      (targetType === 'task' && r.relatedTaskIds.includes(targetId)) ||
      (targetType === 'attachment' && r.attachmentIds.includes(targetId))
    ) {
      push('resource', r.id, r.title, `/knowledge/vault/${r.id}`, 'Linked resource');
    }
  }

  for (const t of snapshot.tasks) {
    if (t.deletedAt) continue;
    if (
      (targetType === 'project' && t.projectId === targetId) ||
      (targetType === 'goal' && t.goalId === targetId) ||
      (targetType === 'learning_topic' && t.learningTopicId === targetId) ||
      (targetType === 'resource' && t.resourceIds.includes(targetId)) ||
      (targetType === 'note' && t.noteIds.includes(targetId))
    ) {
      push('task', t.id, t.title, `/execution/tasks?task=${t.id}`, 'Linked task');
    }
  }

  for (const p of snapshot.projects) {
    if (p.deletedAt) continue;
    if (
      (targetType === 'resource' && p.resourceIds.includes(targetId)) ||
      (targetType === 'note' && p.noteIds.includes(targetId)) ||
      (targetType === 'attachment' && p.attachmentIds.includes(targetId))
    ) {
      push('project', p.id, p.name, `/execution/projects/${p.id}`, 'Project workspace');
    }
  }

  for (const track of snapshot.learningTracks) {
    if (track.deletedAt) continue;
    for (const mod of track.modules) {
      for (const topic of mod.topics) {
        if (
          (targetType === 'resource' && topic.resourceIds.includes(targetId)) ||
          (targetType === 'note' && topic.noteIds.includes(targetId))
        ) {
          push(
            'learning_topic',
            topic.id,
            `${track.name} / ${topic.title}`,
            `/learning?track=${track.id}&topic=${topic.id}`,
            'Learning topic',
          );
        }
      }
    }
  }

  return entries;
}
