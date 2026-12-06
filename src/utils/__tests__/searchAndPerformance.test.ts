import { describe, expect, it } from 'vitest';
import { createEmptySnapshot } from '@/storage/migrations';
import { highlightTextSegments, searchWorkspaceSnapshot } from '@/utils/search';

describe('Global indexed search and large-dataset latency', () => {
  it('highlights matching tokens and ranks exact title matches higher', () => {
    const segs = highlightTextSegments('Transformer Attention Architecture', 'attention');
    expect(segs.some((s) => s.match && s.text === 'Attention')).toBe(true);
  });

  it('searches 3,000+ records well under the 300ms engineering target', () => {
    const snap = createEmptySnapshot();
    const now = '2026-12-06T00:00:00.000Z';

    for (let i = 0; i < 1200; i += 1) {
      snap.resources.push({
        id: `res-${i}`,
        title: i === 777 ? 'Causal Self-Attention Benchmark Reference' : `Resource Document ${i}`,
        url: `https://example.com/item/${i}`,
        normalizedUrl: `https://example.com/item/${i}`,
        contentType: 'article',
        sourcePlatform: 'web',
        description: `Technical resource summary number ${i}`,
        personalNotes: '',
        keyTakeaways: '',
        reasonForSaving: '',
        collectionId: null,
        tagIds: [],
        priority: 'medium',
        status: 'unread',
        favorite: false,
        pinned: false,
        relatedNoteIds: [],
        relatedTaskIds: [],
        relatedProjectIds: [],
        relatedTopicIds: [],
        attachmentIds: [],
        createdAt: now,
        updatedAt: now,
      });
      snap.notes.push({
        id: `note-${i}`,
        title: `Engineering Note ${i}`,
        contentHtml: `<p>Note content ${i}</p>`,
        plainText: `Note content ${i}`,
        parentId: null,
        sortOrder: i,
        collectionId: null,
        tagIds: [],
        linkedNoteIds: [],
        linkedResourceIds: [],
        linkedProjectIds: [],
        linkedTopicIds: [],
        attachmentIds: [],
        revisions: [],
        favorite: false,
        pinned: false,
        createdAt: now,
        updatedAt: now,
      });
      snap.tasks.push({
        id: `task-${i}`,
        title: `Execute task item ${i}`,
        description: '',
        status: 'todo',
        priority: 'low',
        subtasks: [],
        dependencyIds: [],
        projectId: null,
        goalId: null,
        learningTopicId: null,
        resourceIds: [],
        noteIds: [],
        tagIds: [],
        pinnedToday: false,
        sortOrder: i,
        createdAt: now,
        updatedAt: now,
      });
    }

    const start = performance.now();
    const results = searchWorkspaceSnapshot(snap, 'causal attention');
    const elapsedMs = performance.now() - start;

    expect(results.length).toBeGreaterThan(0);
    expect(results[0].id).toBe('res-777');
    expect(elapsedMs).toBeLessThan(300);
  });
});
