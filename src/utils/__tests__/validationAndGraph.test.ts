import { describe, expect, it } from 'vitest';
import { createEmptySnapshot } from '@/storage/migrations';
import type { Collection, Note, Task } from '@/types/domain';
import { buildKnowledgeGraph, getBacklinksForRecord } from '@/utils/graph';
import {
  detectShortcutConflict,
  wouldCreateCollectionCycle,
  wouldCreateNoteCycle,
  wouldCreateTaskDependencyCycle,
} from '@/utils/validation';

describe('Relationship integrity, cycle guards, and backlinks', () => {
  it('prevents circular collection and note nesting', () => {
    const collections = [
      { id: 'c1', parentId: null },
      { id: 'c2', parentId: 'c1' },
      { id: 'c3', parentId: 'c2' },
    ] as Collection[];

    expect(wouldCreateCollectionCycle(collections, 'c1', 'c3')).toBe(true);
    expect(wouldCreateCollectionCycle(collections, 'c1', 'c1')).toBe(true);
    expect(wouldCreateCollectionCycle(collections, 'c3', 'c1')).toBe(false);

    const notes = [
      { id: 'n1', parentId: null },
      { id: 'n2', parentId: 'n1' },
    ] as Note[];
    expect(wouldCreateNoteCycle(notes, 'n1', 'n2')).toBe(true);
    expect(wouldCreateNoteCycle(notes, 'n2', null)).toBe(false);
  });

  it('prevents circular task dependencies', () => {
    const tasks = [
      { id: 't1', dependencyIds: [] },
      { id: 't2', dependencyIds: ['t1'] },
      { id: 't3', dependencyIds: ['t2'] },
    ] as unknown as Task[];

    expect(wouldCreateTaskDependencyCycle(tasks, 't1', 't3')).toBe(true);
    expect(wouldCreateTaskDependencyCycle(tasks, 't1', 't1')).toBe(true);
    expect(wouldCreateTaskDependencyCycle(tasks, 't3', 't1')).toBe(false);
  });

  it('detects keyboard shortcut conflicts', () => {
    const shortcuts = { commandPalette: 'ctrl+k', newNote: 'alt+n' };
    expect(detectShortcutConflict(shortcuts, 'newNote', 'ctrl+k')).toBe('commandPalette');
    expect(detectShortcutConflict(shortcuts, 'newNote', 'alt+p')).toBeNull();
  });

  it('derives graph and backlinks by stable UUID even after target note rename and omits deleted records', () => {
    const snap = createEmptySnapshot();
    const now = '2026-12-06T00:00:00.000Z';
    snap.notes.push(
      {
        id: 'note-a',
        title: 'Source Note',
        contentHtml: '<p>See <a href="#note-note-b" data-wiki-link="true" data-note-id="note-b">Old Title</a></p>',
        plainText: 'See Old Title',
        parentId: null,
        sortOrder: 0,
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
      },
      {
        id: 'note-b',
        title: 'Renamed Target Note',
        contentHtml: '<p>Target body</p>',
        plainText: 'Target body',
        parentId: null,
        sortOrder: 1,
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
      },
      {
        id: 'note-deleted',
        title: 'Deleted Referencer',
        contentHtml: '<p><a href="#note-note-b" data-wiki-link="true" data-note-id="note-b">Target</a></p>',
        plainText: '',
        parentId: null,
        sortOrder: 2,
        collectionId: null,
        tagIds: [],
        linkedNoteIds: ['note-b'],
        linkedResourceIds: [],
        linkedProjectIds: [],
        linkedTopicIds: [],
        attachmentIds: [],
        revisions: [],
        favorite: false,
        pinned: false,
        deletedAt: now,
        createdAt: now,
        updatedAt: now,
      },
    );

    const backlinks = getBacklinksForRecord(snap, 'note', 'note-b');
    expect(backlinks).toHaveLength(1);
    expect(backlinks[0].sourceId).toBe('note-a');

    const graph = buildKnowledgeGraph(snap);
    expect(graph.nodes.map((n) => n.id)).toEqual(['note-a', 'note-b']);
    expect(graph.edges).toHaveLength(1);
  });
});
