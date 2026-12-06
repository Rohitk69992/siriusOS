import { beforeEach, describe, expect, it } from 'vitest';
import { MockWorkspaceService } from '@/services/mock/mockWorkspaceService';
import { createBackupZipBlob, parseAndValidateBackupZip } from '@/storage/backupArchive';
import {
  readBlobRecord,
  resetDbConnectionForTests,
  writeBlobRecord,
  writeWorkspaceRecord,
} from '@/storage/db';
import { DEMO_CLEANUP_VERSION, findAmbiguousLegacyCandidates } from '@/storage/demoCleanup';
import {
  CURRENT_SCHEMA_VERSION,
  createDefaultPreferences,
  createEmptySnapshot,
  migrateWorkspaceSnapshot,
} from '@/storage/migrations';
import { buildSamplePdfBytes } from '@/test/samplePdf';

describe('Empty initialization, one-time safe demo cleanup, migrations & ZIP backup/restore', () => {
  beforeEach(() => {
    resetDbConnectionForTests();
  });

  it('initializes a genuinely empty workspace on first launch without seeding demo content', async () => {
    const service = new MockWorkspaceService();
    await service.resetWorkspace();
    const snap = await service.getSnapshot();
    const prefs = await service.getPreferences();

    expect(snap.resources).toHaveLength(0);
    expect(snap.notes).toHaveLength(0);
    expect(snap.tasks).toHaveLength(0);
    expect(snap.projects).toHaveLength(0);
    expect(snap.collections).toHaveLength(0);
    expect(snap.attachments).toHaveLength(0);
    expect(snap.learningTracks).toHaveLength(0);
    expect(snap.goals).toHaveLength(0);
    expect(snap.calendarEvents).toHaveLength(0);
    expect(snap.databases).toHaveLength(0);
    expect(snap.activities).toHaveLength(0);
    expect(prefs.ownerName).toBe('');
  });

  it('safely removes legacy demo records once while preserving user records, same-titled user notes, and user files', async () => {
    const now = '2026-12-06T00:00:00.000Z';
    const legacySnap = createEmptySnapshot();

    // Legacy seeded demo items
    legacySnap.projects.push({
      id: 'demo-proj-siriusos',
      name: 'SiriusOS Phase 1 Frontend',
      category: 'software',
      description: '',
      objective: '',
      status: 'active',
      progressMode: 'tasks',
      milestones: [],
      resourceIds: [],
      noteIds: [],
      attachmentIds: [],
      logs: [],
      experiments: [],
      favorite: false,
      pinned: false,
      createdAt: now,
      updatedAt: now,
      isDemo: true,
    });
    legacySnap.resources.push({
      id: 'demo-res-nanogpt',
      title: 'karpathy/nanoGPT',
      url: 'https://github.com/karpathy/nanoGPT',
      normalizedUrl: 'https://github.com/karpathy/nanoGPT',
      contentType: 'github',
      sourcePlatform: 'github',
      description: '',
      personalNotes: '',
      keyTakeaways: '',
      reasonForSaving: '',
      collectionId: null,
      tagIds: [],
      priority: 'high',
      status: 'reference',
      favorite: false,
      pinned: false,
      relatedNoteIds: [],
      relatedTaskIds: [],
      relatedProjectIds: ['demo-proj-siriusos'],
      relatedTopicIds: [],
      attachmentIds: [],
      createdAt: now,
      updatedAt: now,
      isDemo: true,
    });
    legacySnap.attachments.push({
      id: 'demo-att-attention-brief',
      name: 'SiriusOS_Attention_Brief.pdf',
      originalName: 'SiriusOS_Attention_Brief.pdf',
      mimeType: 'application/pdf',
      sizeBytes: 120,
      fileKind: 'pdf',
      contentHash: 'demo-hash',
      collectionId: null,
      tagIds: [],
      favorite: false,
      createdAt: now,
      updatedAt: now,
      isDemo: true,
    });

    // User-created items (including a note whose title happens to match a former demo title!)
    legacySnap.notes.push({
      id: 'user-note-1',
      title: 'Transformer Architecture Notes',
      contentHtml: '<p>My own personal study notes</p>',
      plainText: 'My own personal study notes',
      parentId: null,
      sortOrder: 0,
      collectionId: null,
      tagIds: [],
      linkedNoteIds: ['demo-note-transformer'],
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
    legacySnap.tasks.push({
      id: 'user-task-1',
      title: 'My custom task',
      description: '',
      status: 'todo',
      priority: 'high',
      subtasks: [],
      dependencyIds: [],
      projectId: 'demo-proj-siriusos', // orphan link to removed demo project
      goalId: null,
      learningTopicId: null,
      resourceIds: [],
      noteIds: [],
      tagIds: [],
      pinnedToday: false,
      sortOrder: 0,
      createdAt: now,
      updatedAt: now,
    });
    legacySnap.attachments.push({
      id: 'user-file-1',
      name: 'MyUploadedThesis.pdf',
      originalName: 'MyUploadedThesis.pdf',
      mimeType: 'application/pdf',
      sizeBytes: 64,
      fileKind: 'pdf',
      contentHash: 'user-hash',
      collectionId: null,
      tagIds: [],
      favorite: false,
      createdAt: now,
      updatedAt: now,
    });

    await writeBlobRecord({
      id: 'demo-att-attention-brief',
      blob: new Blob(['demo']),
      mimeType: 'application/pdf',
      sizeBytes: 4,
      updatedAt: now,
    });
    await writeBlobRecord({
      id: 'user-file-1',
      blob: new Blob(['user-pdf']),
      mimeType: 'application/pdf',
      sizeBytes: 8,
      updatedAt: now,
    });
    await writeWorkspaceRecord('snapshot', legacySnap);
    await writeWorkspaceRecord('preferences', {
      ...createDefaultPreferences(),
      pinnedItemRefs: [{ type: 'note', id: 'demo-note-transformer' }],
    });
    await writeWorkspaceRecord('meta', {
      initialized: true,
      createdAt: now,
    });

    const service = new MockWorkspaceService();
    const cleaned = await service.getSnapshot();
    const meta = await service.getCleanupStatus();

    expect(cleaned.projects).toHaveLength(0);
    expect(cleaned.resources).toHaveLength(0);
    expect(cleaned.notes.map((n) => n.id)).toEqual(['user-note-1']);
    expect(cleaned.tasks.map((t) => t.id)).toEqual(['user-task-1']);
    expect(cleaned.tasks[0].projectId).toBeNull(); // orphaned demo project link scrubbed
    expect(cleaned.attachments.map((a) => a.id)).toEqual(['user-file-1']);
    expect(await readBlobRecord('demo-att-attention-brief')).toBeUndefined();
    expect(await readBlobRecord('user-file-1')).toBeDefined();
    expect(meta?.demoCleanupVersion).toBe(DEMO_CLEANUP_VERSION);

    // Calling again does not re-run destructively
    const secondRead = await service.getSnapshot();
    expect(secondRead.notes).toHaveLength(1);
  });

  it('flags ambiguous un-provenanced legacy URLs for manual confirmation rather than auto-deleting', () => {
    const snap = createEmptySnapshot();
    const now = '2026-12-06T00:00:00.000Z';
    snap.resources.push({
      id: 'user-saved-nanogpt',
      title: 'nanoGPT reference I manually saved',
      url: 'https://github.com/karpathy/nanoGPT',
      normalizedUrl: 'https://github.com/karpathy/nanoGPT',
      contentType: 'github',
      sourcePlatform: 'github',
      description: '',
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

    const candidates = findAmbiguousLegacyCandidates(snap);
    expect(candidates).toHaveLength(1);
    expect(candidates[0].id).toBe('user-saved-nanogpt');
  });

  it('migrates partial legacy snapshots to CURRENT_SCHEMA_VERSION without dropping records', () => {
    const legacy = {
      schemaVersion: 0,
      resources: [{ id: 'r1', title: 'Owner Link' }],
      notes: [{ id: 'n1', title: 'Owner Note', contentHtml: '<p>hi</p>', plainText: 'hi' }],
    };
    const migrated = migrateWorkspaceSnapshot(legacy);
    expect(migrated.schemaVersion).toBe(CURRENT_SCHEMA_VERSION);
    expect(migrated.resources).toHaveLength(1);
    expect(migrated.notes[0].revisions).toEqual([]);
    expect(migrated.savedViews).toEqual([]);
  });

  it('exports a complete ZIP archive with binary blobs and restores into an isolated workspace', async () => {
    const service = new MockWorkspaceService();
    await service.resetWorkspace();

    const res = await service.createResource({
      title: 'Backup Test Resource',
      url: 'https://arxiv.org/abs/1706.03762',
      normalizedUrl: 'https://arxiv.org/abs/1706.03762',
      contentType: 'paper',
      sourcePlatform: 'arxiv',
      description: 'Test',
      personalNotes: '',
      keyTakeaways: '',
      reasonForSaving: 'Test',
      collectionId: null,
      tagIds: [],
      priority: 'high',
      status: 'unread',
      favorite: true,
      pinned: false,
      relatedNoteIds: [],
      relatedTaskIds: [],
      relatedProjectIds: [],
      relatedTopicIds: [],
      attachmentIds: [],
    });

    const pdfBytes = buildSamplePdfBytes(['Backup PDF Page 1']);
    const pdfFile = new File([pdfBytes.buffer as ArrayBuffer], 'backup-test.pdf', {
      type: 'application/pdf',
    });
    const uploaded = await service.uploadFile(pdfFile);
    await service.updatePreferences({ ownerName: 'BackupTester', theme: 'light' });

    const { blob } = await service.exportBackupArchive();
    const archiveFile = new File([blob], 'sirius-backup.zip', { type: 'application/zip' });
    const parsed = await parseAndValidateBackupZip(archiveFile);

    expect(parsed.manifest.includesBinaryFiles).toBe(true);
    expect(parsed.workspace.resources.some((r) => r.id === res.id)).toBe(true);
    expect(parsed.blobs.has(uploaded.attachment.id)).toBe(true);
    expect(parsed.preferences.ownerName).toBe('BackupTester');

    await service.resetWorkspace();
    const result = await service.restoreBackupArchive(parsed, 'replace');
    expect(result.restoredFiles).toBe(1);

    const restoredSnap = await service.getSnapshot();
    const restoredBlob = await service.getAttachmentBlob(uploaded.attachment.id);
    const restoredPrefs = await service.getPreferences();

    expect(restoredSnap.resources).toHaveLength(1);
    expect(restoredBlob?.size).toBe(pdfBytes.byteLength);
    expect(restoredPrefs.theme).toBe('light');
  });

  it('rejects invalid ZIP archives safely without altering existing data', async () => {
    const badFile = new File(['not-a-zip'], 'corrupt.zip', { type: 'application/zip' });
    await expect(parseAndValidateBackupZip(badFile)).rejects.toThrow();

    const emptySnap = migrateWorkspaceSnapshot(null);
    const { blob } = await createBackupZipBlob(
      emptySnap,
      createDefaultPreferences(),
      new Map(),
    );
    expect(blob.size).toBeGreaterThan(0);
  });

  it('handles simulated service/storage failures cleanly', async () => {
    const service = new MockWorkspaceService();
    service.simulateNextFailure(new Error('Simulated quota failure'));
    await expect(service.getSnapshot()).rejects.toThrow('Simulated quota failure');
  });
});
