import type {
  ParsedBackupArchive,
  RestoreMode,
  RestoreResult,
} from '@/types/backup';
import type {
  ActivityRecord,
  Attachment,
  CalendarEvent,
  Collection,
  CustomDatabase,
  EntityType,
  FileKind,
  FocusSession,
  Goal,
  InboxItem,
  LearningSession,
  LearningTrack,
  Note,
  Project,
  Resource,
  SavedCustomView,
  Tag,
  Task,
  WorkspaceSnapshot,
} from '@/types/domain';
import type { WorkspaceServiceContract } from '@/types/services';
import type { WorkspacePreferences } from '@/types/settings';
import { createBackupZipBlob, parseAndValidateBackupZip } from '@/storage/backupArchive';
import {
  clearAllBlobs,
  deleteBlobRecord,
  listAllBlobRecords,
  readBlobRecord,
  readWorkspaceRecord,
  StorageQuotaError,
  writeBlobRecord,
  writeWorkspaceRecord,
  type WorkspaceMetaRecord,
} from '@/storage/db';
import {
  DEMO_CLEANUP_VERSION,
  performSafeDemoCleanup,
  VERIFIED_DEMO_SEED_IDS,
} from '@/storage/demoCleanup';
import {
  createDefaultPreferences,
  createEmptySnapshot,
  migratePreferences,
  migrateWorkspaceSnapshot,
} from '@/storage/migrations';
import { getTodayDateKey } from '@/utils/dates';
import { extractLinkedNoteIdsFromHtml } from '@/utils/graph';
import { computeBlobSha256 } from '@/utils/hash';
import { evaluateRecurringTasks } from '@/utils/recurrence';
import { sanitizeRichHtml, stripHtmlToText } from '@/utils/sanitize';
import { normalizeUrlForDedupe, validateSafeUrl } from '@/utils/url';
import { generateId } from '@/utils/uuid';
import {
  wouldCreateCollectionCycle,
  wouldCreateNoteCycle,
  wouldCreateTaskDependencyCycle,
} from '@/utils/validation';

export const MAX_PROTOTYPE_FILE_BYTES = 50 * 1024 * 1024; // 50 MB browser limit

function detectFileKind(file: File): FileKind {
  const mime = file.type.toLowerCase();
  const ext = file.name.split('.').pop()?.toLowerCase() ?? '';
  if (mime === 'application/pdf' || ext === 'pdf') return 'pdf';
  if (mime.startsWith('image/') || ['png', 'jpg', 'jpeg', 'gif', 'webp', 'svg'].includes(ext)) {
    return 'image';
  }
  if (ext === 'md' || ext === 'markdown' || mime === 'text/markdown') return 'markdown';
  if (mime.startsWith('text/') || ['txt', 'csv', 'json', 'log', 'ts', 'py'].includes(ext)) {
    return 'text';
  }
  if (['doc', 'docx', 'odt', 'rtf'].includes(ext) || mime.includes('word')) return 'doc';
  if (['ppt', 'pptx', 'odp', 'key'].includes(ext) || mime.includes('presentation')) {
    return 'presentation';
  }
  if (['xls', 'xlsx', 'ods'].includes(ext) || mime.includes('spreadsheet') || mime.includes('excel')) {
    return 'spreadsheet';
  }
  return 'other';
}

export class MockWorkspaceService implements WorkspaceServiceContract {
  private writeQueue: Promise<unknown> = Promise.resolve();
  private simulatedFailureError: Error | null = null;

  /** Test helper to simulate storage/service failures without modifying production code paths. */
  public simulateNextFailure(error: Error | null): void {
    this.simulatedFailureError = error;
  }

  private assertNotSimulatedFailure(): void {
    if (this.simulatedFailureError) {
      const err = this.simulatedFailureError;
      this.simulatedFailureError = null;
      throw err;
    }
  }

  private enqueueWrite<T>(task: () => Promise<T>): Promise<T> {
    const run = this.writeQueue.then(async () => {
      this.assertNotSimulatedFailure();
      return task();
    });
    this.writeQueue = run.catch(() => undefined);
    return run;
  }

  private async ensureInitialized(): Promise<{
    snapshot: WorkspaceSnapshot;
    preferences: WorkspacePreferences;
  }> {
    const [rawSnapshot, rawPrefs, meta] = await Promise.all([
      readWorkspaceRecord<WorkspaceSnapshot>('snapshot'),
      readWorkspaceRecord<WorkspacePreferences>('preferences'),
      readWorkspaceRecord<WorkspaceMetaRecord>('meta'),
    ]);

    if (!meta?.initialized) {
      const snapshot = createEmptySnapshot();
      const prefs = migratePreferences(rawPrefs);
      const now = new Date().toISOString();
      await writeWorkspaceRecord('snapshot', snapshot);
      await writeWorkspaceRecord('preferences', prefs);
      await writeWorkspaceRecord('meta', {
        initialized: true,
        demoCleanupVersion: DEMO_CLEANUP_VERSION,
        createdAt: now,
      });
      return { snapshot, preferences: prefs };
    }

    let snapshot = migrateWorkspaceSnapshot(rawSnapshot);
    let prefs = migratePreferences(rawPrefs);

    if ((meta.demoCleanupVersion ?? 0) < DEMO_CLEANUP_VERSION) {
      const cleanup = performSafeDemoCleanup(snapshot);
      snapshot = cleanup.cleanedSnapshot;

      for (const attId of cleanup.removedAttachmentIds) {
        await deleteBlobRecord(attId).catch(() => undefined);
      }

      if (cleanup.removedCount > 0) {
        const nextPinned = prefs.pinnedItemRefs.filter(
          (ref) => !VERIFIED_DEMO_SEED_IDS.has(ref.id),
        );
        const nextDefaultCol =
          prefs.defaultCollectionId && VERIFIED_DEMO_SEED_IDS.has(prefs.defaultCollectionId)
            ? null
            : prefs.defaultCollectionId;
        prefs = {
          ...prefs,
          pinnedItemRefs: nextPinned,
          defaultCollectionId: nextDefaultCol,
        };
        await writeWorkspaceRecord('snapshot', snapshot);
        await writeWorkspaceRecord('preferences', prefs);
      }

      await writeWorkspaceRecord('meta', {
        ...meta,
        demoCleanupVersion: DEMO_CLEANUP_VERSION,
        lastCleanupRemovedCount: cleanup.removedCount,
        lastCleanupAt: new Date().toISOString(),
      });
    }

    return { snapshot, preferences: prefs };
  }

  private async commitSnapshot(
    updater: (snap: WorkspaceSnapshot, prefs: WorkspacePreferences) => WorkspaceSnapshot | Promise<WorkspaceSnapshot>,
  ): Promise<WorkspaceSnapshot> {
    return this.enqueueWrite(async () => {
      const { snapshot, preferences } = await this.ensureInitialized();
      const next = await updater(structuredClone(snapshot), preferences);
      await writeWorkspaceRecord('snapshot', next);
      return next;
    });
  }

  private pushActivity(
    snap: WorkspaceSnapshot,
    action: string,
    entityType: EntityType,
    entityId: string,
    entityTitle: string,
    details?: string,
  ): void {
    const entry: ActivityRecord = {
      id: generateId(),
      action,
      entityType,
      entityId,
      entityTitle,
      timestamp: new Date().toISOString(),
      details,
    };
    snap.activities = [entry, ...snap.activities].slice(0, 250);
  }

  async getSnapshot(): Promise<WorkspaceSnapshot> {
    this.assertNotSimulatedFailure();
    const { snapshot } = await this.ensureInitialized();
    return snapshot;
  }

  async getPreferences(): Promise<WorkspacePreferences> {
    this.assertNotSimulatedFailure();
    const { preferences } = await this.ensureInitialized();
    return preferences;
  }

  async updatePreferences(patch: Partial<WorkspacePreferences>): Promise<WorkspacePreferences> {
    return this.enqueueWrite(async () => {
      const { preferences } = await this.ensureInitialized();
      const next: WorkspacePreferences = {
        ...preferences,
        ...patch,
        updatedAt: new Date().toISOString(),
      };
      await writeWorkspaceRecord('preferences', next);
      return next;
    });
  }

  async getCleanupStatus(): Promise<WorkspaceMetaRecord | undefined> {
    this.assertNotSimulatedFailure();
    await this.ensureInitialized();
    return readWorkspaceRecord<WorkspaceMetaRecord>('meta');
  }

  async resetWorkspace(): Promise<WorkspaceSnapshot> {
    return this.enqueueWrite(async () => {
      await this.ensureInitialized();
      await clearAllBlobs();
      const empty = createEmptySnapshot();
      await writeWorkspaceRecord('snapshot', empty);
      await writeWorkspaceRecord('meta', {
        initialized: true,
        demoCleanupVersion: DEMO_CLEANUP_VERSION,
        createdAt: new Date().toISOString(),
      });
      return empty;
    });
  }

  // Inbox
  async createInboxItem(
    item: Omit<InboxItem, 'id' | 'createdAt' | 'updatedAt'>,
  ): Promise<InboxItem> {
    const now = new Date().toISOString();
    const created: InboxItem = { ...item, id: generateId(), createdAt: now, updatedAt: now };
    await this.commitSnapshot((snap) => {
      snap.inbox.unshift(created);
      this.pushActivity(snap, 'Captured to Inbox', 'inbox', created.id, created.title);
      return snap;
    });
    return created;
  }

  async updateInboxItem(id: string, patch: Partial<InboxItem>): Promise<InboxItem> {
    let updated!: InboxItem;
    await this.commitSnapshot((snap) => {
      const idx = snap.inbox.findIndex((i) => i.id === id);
      if (idx === -1) throw new Error('Inbox item not found.');
      updated = { ...snap.inbox[idx], ...patch, id, updatedAt: new Date().toISOString() };
      snap.inbox[idx] = updated;
      return snap;
    });
    return updated;
  }

  async softDeleteInboxItem(id: string): Promise<void> {
    const now = new Date().toISOString();
    await this.commitSnapshot((snap) => {
      const idx = snap.inbox.findIndex((i) => i.id === id);
      if (idx !== -1) snap.inbox[idx] = { ...snap.inbox[idx], deletedAt: now, updatedAt: now };
      return snap;
    });
  }

  // Resources
  async createResource(
    input: Omit<Resource, 'id' | 'createdAt' | 'updatedAt'>,
  ): Promise<Resource> {
    const urlCheck = validateSafeUrl(input.url);
    if (!urlCheck.valid || !urlCheck.url || !urlCheck.normalizedUrl) {
      throw new Error(urlCheck.error ?? 'Invalid resource URL.');
    }

    const now = new Date().toISOString();
    const created: Resource = {
      ...input,
      id: generateId(),
      url: urlCheck.url,
      normalizedUrl: urlCheck.normalizedUrl,
      createdAt: now,
      updatedAt: now,
    };

    await this.commitSnapshot((snap) => {
      const duplicate = snap.resources.find(
        (r) => !r.deletedAt && r.normalizedUrl === created.normalizedUrl,
      );
      if (duplicate) {
        throw new Error(`Duplicate URL detected: already saved as "${duplicate.title}".`);
      }
      snap.resources.unshift(created);
      this.pushActivity(snap, 'Saved resource', 'resource', created.id, created.title);
      return snap;
    });
    return created;
  }

  async updateResource(id: string, patch: Partial<Resource>): Promise<Resource> {
    let updated!: Resource;
    await this.commitSnapshot((snap) => {
      const idx = snap.resources.findIndex((r) => r.id === id);
      if (idx === -1) throw new Error('Resource not found.');

      let nextUrl = snap.resources[idx].url;
      let nextNormalized = snap.resources[idx].normalizedUrl;
      if (patch.url && patch.url !== snap.resources[idx].url) {
        const urlCheck = validateSafeUrl(patch.url);
        if (!urlCheck.valid || !urlCheck.url || !urlCheck.normalizedUrl) {
          throw new Error(urlCheck.error ?? 'Invalid resource URL.');
        }
        nextUrl = urlCheck.url;
        nextNormalized = urlCheck.normalizedUrl;
      }

      updated = {
        ...snap.resources[idx],
        ...patch,
        id,
        url: nextUrl,
        normalizedUrl: nextNormalized,
        updatedAt: new Date().toISOString(),
      };
      snap.resources[idx] = updated;
      this.pushActivity(snap, 'Updated resource', 'resource', updated.id, updated.title);
      return snap;
    });
    return updated;
  }

  async softDeleteResource(id: string): Promise<void> {
    const now = new Date().toISOString();
    await this.commitSnapshot((snap) => {
      const idx = snap.resources.findIndex((r) => r.id === id);
      if (idx !== -1) {
        snap.resources[idx] = { ...snap.resources[idx], deletedAt: now, updatedAt: now };
        this.pushActivity(snap, 'Moved resource to Trash', 'resource', id, snap.resources[idx].title);
      }
      return snap;
    });
  }

  // Collections & Tags
  async createCollection(
    input: Omit<Collection, 'id' | 'createdAt' | 'updatedAt'>,
  ): Promise<Collection> {
    const now = new Date().toISOString();
    const created: Collection = { ...input, id: generateId(), createdAt: now, updatedAt: now };
    await this.commitSnapshot((snap) => {
      snap.collections.push(created);
      this.pushActivity(snap, 'Created collection', 'collection', created.id, created.name);
      return snap;
    });
    return created;
  }

  async updateCollection(id: string, patch: Partial<Collection>): Promise<Collection> {
    let updated!: Collection;
    await this.commitSnapshot((snap) => {
      const idx = snap.collections.findIndex((c) => c.id === id);
      if (idx === -1) throw new Error('Collection not found.');
      if (patch.parentId !== undefined) {
        if (wouldCreateCollectionCycle(snap.collections, id, patch.parentId)) {
          throw new Error('Cannot move a collection inside itself or one of its descendants.');
        }
      }
      updated = { ...snap.collections[idx], ...patch, id, updatedAt: new Date().toISOString() };
      snap.collections[idx] = updated;
      return snap;
    });
    return updated;
  }

  async softDeleteCollection(id: string): Promise<void> {
    const now = new Date().toISOString();
    await this.commitSnapshot((snap) => {
      const idx = snap.collections.findIndex((c) => c.id === id);
      if (idx !== -1) {
        snap.collections[idx] = { ...snap.collections[idx], deletedAt: now, updatedAt: now };
        // Detach child collections to root so nothing becomes orphaned invisibly
        snap.collections = snap.collections.map((c) =>
          c.parentId === id ? { ...c, parentId: null, updatedAt: now } : c,
        );
        this.pushActivity(snap, 'Moved collection to Trash', 'collection', id, snap.collections[idx].name);
      }
      return snap;
    });
  }

  async createTag(name: string, color?: string): Promise<Tag> {
    const trimmed = name.trim().toLowerCase();
    if (!trimmed) throw new Error('Tag name cannot be empty.');
    let result!: Tag;
    await this.commitSnapshot((snap) => {
      const existing = snap.tags.find((t) => t.name.toLowerCase() === trimmed);
      if (existing) {
        result = existing;
        return snap;
      }
      const now = new Date().toISOString();
      result = { id: generateId(), name: trimmed, color, createdAt: now, updatedAt: now };
      snap.tags.push(result);
      return snap;
    });
    return result;
  }

  async deleteTag(id: string): Promise<void> {
    await this.commitSnapshot((snap) => {
      snap.tags = snap.tags.filter((t) => t.id !== id);
      snap.resources = snap.resources.map((r) => ({
        ...r,
        tagIds: r.tagIds.filter((tid) => tid !== id),
      }));
      snap.notes = snap.notes.map((n) => ({
        ...n,
        tagIds: n.tagIds.filter((tid) => tid !== id),
      }));
      snap.tasks = snap.tasks.map((t) => ({
        ...t,
        tagIds: t.tagIds.filter((tid) => tid !== id),
      }));
      snap.attachments = snap.attachments.map((a) => ({
        ...a,
        tagIds: a.tagIds.filter((tid) => tid !== id),
      }));
      return snap;
    });
  }

  // Notes
  async createNote(input: Omit<Note, 'id' | 'createdAt' | 'updatedAt'>): Promise<Note> {
    const now = new Date().toISOString();
    const safeHtml = sanitizeRichHtml(input.contentHtml || '<p></p>');
    const extractedLinks = extractLinkedNoteIdsFromHtml(safeHtml);
    const created: Note = {
      ...input,
      id: generateId(),
      contentHtml: safeHtml,
      plainText: stripHtmlToText(safeHtml),
      linkedNoteIds: Array.from(new Set([...input.linkedNoteIds, ...extractedLinks])),
      createdAt: now,
      updatedAt: now,
    };

    await this.commitSnapshot((snap) => {
      snap.notes.unshift(created);
      this.pushActivity(snap, 'Created note', 'note', created.id, created.title || 'Untitled note');
      return snap;
    });
    return created;
  }

  async updateNote(
    id: string,
    patch: Partial<Note>,
    options?: { recordRevision?: boolean; revisionSummary?: string },
  ): Promise<Note> {
    let updated!: Note;
    await this.commitSnapshot((snap) => {
      const idx = snap.notes.findIndex((n) => n.id === id);
      if (idx === -1) throw new Error('Note not found.');
      const existing = snap.notes[idx];

      if (patch.parentId !== undefined && wouldCreateNoteCycle(snap.notes, id, patch.parentId)) {
        throw new Error('Cannot nest a note inside itself or one of its child pages.');
      }

      const nextHtml =
        patch.contentHtml !== undefined ? sanitizeRichHtml(patch.contentHtml) : existing.contentHtml;
      const htmlLinks = extractLinkedNoteIdsFromHtml(nextHtml);
      const mergedNoteLinks =
        patch.linkedNoteIds !== undefined
          ? Array.from(new Set([...patch.linkedNoteIds, ...htmlLinks]))
          : Array.from(new Set([...existing.linkedNoteIds, ...htmlLinks])).filter(
              (lid) => htmlLinks.includes(lid) || existing.linkedNoteIds.includes(lid),
            );

      const now = new Date().toISOString();
      let revisions = existing.revisions;
      if (options?.recordRevision) {
        revisions = [
          {
            id: generateId(),
            timestamp: now,
            summary: options.revisionSummary || 'Manual snapshot',
            title: existing.title,
            contentHtml: existing.contentHtml,
          },
          ...revisions,
        ].slice(0, 25);
      }

      updated = {
        ...existing,
        ...patch,
        id,
        contentHtml: nextHtml,
        plainText: stripHtmlToText(nextHtml),
        linkedNoteIds: mergedNoteLinks,
        revisions,
        updatedAt: now,
      };
      snap.notes[idx] = updated;
      return snap;
    });
    return updated;
  }

  async softDeleteNote(id: string): Promise<void> {
    const now = new Date().toISOString();
    await this.commitSnapshot((snap) => {
      const idx = snap.notes.findIndex((n) => n.id === id);
      if (idx !== -1) {
        snap.notes[idx] = { ...snap.notes[idx], deletedAt: now, updatedAt: now };
        this.pushActivity(snap, 'Moved note to Trash', 'note', id, snap.notes[idx].title);
      }
      return snap;
    });
  }

  // Library / Attachments
  async uploadFile(
    file: File,
    options?: { collectionId?: string | null; tagIds?: string[] },
  ): Promise<{ attachment: Attachment; duplicateOf?: Attachment }> {
    if (file.size > MAX_PROTOTYPE_FILE_BYTES) {
      throw new Error(
        `File "${file.name}" exceeds the 50 MB prototype browser upload limit.`,
      );
    }

    const contentHash = await computeBlobSha256(file);
    const { snapshot } = await this.ensureInitialized();
    const existingDup = snapshot.attachments.find(
      (a) => !a.deletedAt && a.contentHash === contentHash && a.sizeBytes === file.size,
    );

    const id = generateId();
    const now = new Date().toISOString();
    const fileKind = detectFileKind(file);
    let snippet = '';
    if (fileKind === 'text' || fileKind === 'markdown') {
      try {
        snippet = (await file.text()).slice(0, 400);
      } catch {
        snippet = '';
      }
    }

    const attachment: Attachment = {
      id,
      name: file.name,
      originalName: file.name,
      mimeType: file.type || 'application/octet-stream',
      sizeBytes: file.size,
      fileKind,
      contentHash,
      collectionId: options?.collectionId ?? null,
      tagIds: options?.tagIds ?? [],
      lastReadPage: fileKind === 'pdf' ? 1 : undefined,
      readingProgressPct: fileKind === 'pdf' ? 0 : undefined,
      extractedTextSnippet: snippet || undefined,
      favorite: false,
      createdAt: now,
      updatedAt: now,
      lastOpenedAt: now,
    };

    try {
      await writeBlobRecord({
        id,
        blob: file,
        mimeType: attachment.mimeType,
        sizeBytes: file.size,
        updatedAt: now,
      });
      await this.commitSnapshot((snap) => {
        snap.attachments.unshift(attachment);
        this.pushActivity(snap, 'Uploaded file', 'attachment', attachment.id, attachment.name);
        return snap;
      });
    } catch (err) {
      await deleteBlobRecord(id).catch(() => undefined);
      if (err instanceof StorageQuotaError) {
        throw err;
      }
      throw err;
    }

    return { attachment, duplicateOf: existingDup };
  }

  async updateAttachment(id: string, patch: Partial<Attachment>): Promise<Attachment> {
    let updated!: Attachment;
    await this.commitSnapshot((snap) => {
      const idx = snap.attachments.findIndex((a) => a.id === id);
      if (idx === -1) throw new Error('File record not found.');
      updated = { ...snap.attachments[idx], ...patch, id, updatedAt: new Date().toISOString() };
      snap.attachments[idx] = updated;
      return snap;
    });
    return updated;
  }

  async getAttachmentBlob(id: string): Promise<Blob | null> {
    this.assertNotSimulatedFailure();
    const rec = await readBlobRecord(id);
    return rec?.blob ?? null;
  }

  async softDeleteAttachment(id: string): Promise<void> {
    const now = new Date().toISOString();
    await this.commitSnapshot((snap) => {
      const idx = snap.attachments.findIndex((a) => a.id === id);
      if (idx !== -1) {
        snap.attachments[idx] = { ...snap.attachments[idx], deletedAt: now, updatedAt: now };
        this.pushActivity(snap, 'Moved file to Trash', 'attachment', id, snap.attachments[idx].name);
      }
      return snap;
    });
  }

  // Tasks
  async createTask(input: Omit<Task, 'id' | 'createdAt' | 'updatedAt'>): Promise<Task> {
    const now = new Date().toISOString();
    const created: Task = {
      ...input,
      id: generateId(),
      completedAt: input.status === 'done' ? now : null,
      createdAt: now,
      updatedAt: now,
    };
    await this.commitSnapshot((snap) => {
      for (const depId of created.dependencyIds) {
        if (wouldCreateTaskDependencyCycle(snap.tasks, created.id, depId)) {
          throw new Error('Circular task dependency detected.');
        }
      }
      snap.tasks.unshift(created);
      this.pushActivity(snap, 'Created task', 'task', created.id, created.title);
      return snap;
    });
    return created;
  }

  async updateTask(id: string, patch: Partial<Task>): Promise<Task> {
    let updated!: Task;
    await this.commitSnapshot((snap) => {
      const idx = snap.tasks.findIndex((t) => t.id === id);
      if (idx === -1) throw new Error('Task not found.');
      const existing = snap.tasks[idx];

      if (patch.dependencyIds) {
        for (const depId of patch.dependencyIds) {
          if (wouldCreateTaskDependencyCycle(snap.tasks, id, depId)) {
            throw new Error('Cannot add a circular task dependency.');
          }
        }
      }

      const now = new Date().toISOString();
      let completedAt = existing.completedAt;
      if (patch.status === 'done' && existing.status !== 'done') {
        completedAt = now;
      } else if (patch.status && patch.status !== 'done') {
        completedAt = null;
      }

      updated = {
        ...existing,
        ...patch,
        id,
        completedAt: patch.completedAt !== undefined ? patch.completedAt : completedAt,
        updatedAt: now,
      };
      snap.tasks[idx] = updated;
      if (patch.status === 'done' && existing.status !== 'done') {
        this.pushActivity(snap, 'Completed task', 'task', updated.id, updated.title);
      }
      return snap;
    });
    return updated;
  }

  async softDeleteTask(id: string): Promise<void> {
    const now = new Date().toISOString();
    await this.commitSnapshot((snap) => {
      const idx = snap.tasks.findIndex((t) => t.id === id);
      if (idx !== -1) {
        snap.tasks[idx] = { ...snap.tasks[idx], deletedAt: now, updatedAt: now };
        this.pushActivity(snap, 'Moved task to Trash', 'task', id, snap.tasks[idx].title);
      }
      return snap;
    });
  }

  async runRecurrenceCheck(referenceDate?: string): Promise<Task[]> {
    let createdTasks: Task[] = [];
    await this.commitSnapshot((snap, prefs) => {
      const todayKey = referenceDate ?? getTodayDateKey(prefs.timezone);
      const { newTasks, templatePatches } = evaluateRecurringTasks(snap.tasks, todayKey);
      if (newTasks.length === 0 && templatePatches.length === 0) return snap;

      createdTasks = newTasks;
      const patchMap = new Map(templatePatches.map((p) => [p.id, p.lastGeneratedDate]));
      snap.tasks = [
        ...newTasks,
        ...snap.tasks.map((t) => {
          const genDate = patchMap.get(t.id);
          if (!genDate || !t.recurrence) return t;
          return {
            ...t,
            recurrence: { ...t.recurrence, lastGeneratedDate: genDate },
          };
        }),
      ];
      return snap;
    });
    return createdTasks;
  }

  // Projects
  async createProject(input: Omit<Project, 'id' | 'createdAt' | 'updatedAt'>): Promise<Project> {
    const now = new Date().toISOString();
    const created: Project = { ...input, id: generateId(), createdAt: now, updatedAt: now };
    await this.commitSnapshot((snap) => {
      snap.projects.unshift(created);
      this.pushActivity(snap, 'Created project', 'project', created.id, created.name);
      return snap;
    });
    return created;
  }

  async updateProject(id: string, patch: Partial<Project>): Promise<Project> {
    let updated!: Project;
    await this.commitSnapshot((snap) => {
      const idx = snap.projects.findIndex((p) => p.id === id);
      if (idx === -1) throw new Error('Project not found.');
      updated = { ...snap.projects[idx], ...patch, id, updatedAt: new Date().toISOString() };
      snap.projects[idx] = updated;
      return snap;
    });
    return updated;
  }

  async softDeleteProject(id: string): Promise<void> {
    const now = new Date().toISOString();
    await this.commitSnapshot((snap) => {
      const idx = snap.projects.findIndex((p) => p.id === id);
      if (idx !== -1) {
        snap.projects[idx] = { ...snap.projects[idx], deletedAt: now, updatedAt: now };
        this.pushActivity(snap, 'Moved project to Trash', 'project', id, snap.projects[idx].name);
      }
      return snap;
    });
  }

  // Learning OS
  async createLearningTrack(
    input: Omit<LearningTrack, 'id' | 'createdAt' | 'updatedAt'>,
  ): Promise<LearningTrack> {
    const now = new Date().toISOString();
    const created: LearningTrack = { ...input, id: generateId(), createdAt: now, updatedAt: now };
    await this.commitSnapshot((snap) => {
      snap.learningTracks.push(created);
      this.pushActivity(snap, 'Created learning track', 'learning_track', created.id, created.name);
      return snap;
    });
    return created;
  }

  async updateLearningTrack(id: string, patch: Partial<LearningTrack>): Promise<LearningTrack> {
    let updated!: LearningTrack;
    await this.commitSnapshot((snap) => {
      const idx = snap.learningTracks.findIndex((t) => t.id === id);
      if (idx === -1) throw new Error('Learning track not found.');
      updated = {
        ...snap.learningTracks[idx],
        ...patch,
        id,
        updatedAt: new Date().toISOString(),
      };
      snap.learningTracks[idx] = updated;
      return snap;
    });
    return updated;
  }

  async softDeleteLearningTrack(id: string): Promise<void> {
    const now = new Date().toISOString();
    await this.commitSnapshot((snap) => {
      const idx = snap.learningTracks.findIndex((t) => t.id === id);
      if (idx !== -1) {
        snap.learningTracks[idx] = { ...snap.learningTracks[idx], deletedAt: now, updatedAt: now };
      }
      return snap;
    });
  }

  async createLearningSession(
    input: Omit<LearningSession, 'id' | 'createdAt' | 'updatedAt'>,
  ): Promise<LearningSession> {
    const now = new Date().toISOString();
    const created: LearningSession = { ...input, id: generateId(), createdAt: now, updatedAt: now };
    await this.commitSnapshot((snap) => {
      snap.learningSessions.unshift(created);
      this.pushActivity(
        snap,
        'Logged learning session',
        'learning_topic',
        created.topicId,
        created.objective || 'Study Session',
        `${created.durationMinutes} min`,
      );
      return snap;
    });
    return created;
  }

  // Goals
  async createGoal(input: Omit<Goal, 'id' | 'createdAt' | 'updatedAt'>): Promise<Goal> {
    const now = new Date().toISOString();
    const created: Goal = { ...input, id: generateId(), createdAt: now, updatedAt: now };
    await this.commitSnapshot((snap) => {
      snap.goals.unshift(created);
      this.pushActivity(snap, 'Created goal', 'goal', created.id, created.title);
      return snap;
    });
    return created;
  }

  async updateGoal(id: string, patch: Partial<Goal>): Promise<Goal> {
    let updated!: Goal;
    await this.commitSnapshot((snap) => {
      const idx = snap.goals.findIndex((g) => g.id === id);
      if (idx === -1) throw new Error('Goal not found.');
      updated = { ...snap.goals[idx], ...patch, id, updatedAt: new Date().toISOString() };
      snap.goals[idx] = updated;
      return snap;
    });
    return updated;
  }

  async softDeleteGoal(id: string): Promise<void> {
    const now = new Date().toISOString();
    await this.commitSnapshot((snap) => {
      const idx = snap.goals.findIndex((g) => g.id === id);
      if (idx !== -1) snap.goals[idx] = { ...snap.goals[idx], deletedAt: now, updatedAt: now };
      return snap;
    });
  }

  // Calendar
  async createCalendarEvent(
    input: Omit<CalendarEvent, 'id' | 'createdAt' | 'updatedAt'>,
  ): Promise<CalendarEvent> {
    const now = new Date().toISOString();
    const created: CalendarEvent = { ...input, id: generateId(), createdAt: now, updatedAt: now };
    await this.commitSnapshot((snap) => {
      snap.calendarEvents.push(created);
      this.pushActivity(snap, 'Scheduled calendar event', 'calendar_event', created.id, created.title);
      return snap;
    });
    return created;
  }

  async updateCalendarEvent(id: string, patch: Partial<CalendarEvent>): Promise<CalendarEvent> {
    let updated!: CalendarEvent;
    await this.commitSnapshot((snap) => {
      const idx = snap.calendarEvents.findIndex((e) => e.id === id);
      if (idx === -1) throw new Error('Calendar event not found.');
      updated = { ...snap.calendarEvents[idx], ...patch, id, updatedAt: new Date().toISOString() };
      snap.calendarEvents[idx] = updated;
      return snap;
    });
    return updated;
  }

  async softDeleteCalendarEvent(id: string): Promise<void> {
    const now = new Date().toISOString();
    await this.commitSnapshot((snap) => {
      const idx = snap.calendarEvents.findIndex((e) => e.id === id);
      if (idx !== -1) {
        snap.calendarEvents[idx] = { ...snap.calendarEvents[idx], deletedAt: now, updatedAt: now };
      }
      return snap;
    });
  }

  // Focus
  async recordFocusSession(
    input: Omit<FocusSession, 'id' | 'createdAt'>,
  ): Promise<FocusSession> {
    const created: FocusSession = {
      ...input,
      id: generateId(),
      createdAt: new Date().toISOString(),
    };
    await this.commitSnapshot((snap) => {
      snap.focusSessions.unshift(created);
      this.pushActivity(
        snap,
        'Completed focus session',
        'task',
        created.taskId ?? created.id,
        created.title,
        `${Math.round(created.elapsedSeconds / 60)} min`,
      );
      return snap;
    });
    return created;
  }

  // Databases
  async createDatabase(
    input: Omit<CustomDatabase, 'id' | 'createdAt' | 'updatedAt'>,
  ): Promise<CustomDatabase> {
    const now = new Date().toISOString();
    const created: CustomDatabase = { ...input, id: generateId(), createdAt: now, updatedAt: now };
    await this.commitSnapshot((snap) => {
      snap.databases.push(created);
      this.pushActivity(snap, 'Created custom database', 'database', created.id, created.name);
      return snap;
    });
    return created;
  }

  async updateDatabase(id: string, patch: Partial<CustomDatabase>): Promise<CustomDatabase> {
    let updated!: CustomDatabase;
    await this.commitSnapshot((snap) => {
      const idx = snap.databases.findIndex((d) => d.id === id);
      if (idx === -1) throw new Error('Custom database not found.');
      updated = { ...snap.databases[idx], ...patch, id, updatedAt: new Date().toISOString() };
      snap.databases[idx] = updated;
      return snap;
    });
    return updated;
  }

  async softDeleteDatabase(id: string): Promise<void> {
    const now = new Date().toISOString();
    await this.commitSnapshot((snap) => {
      const idx = snap.databases.findIndex((d) => d.id === id);
      if (idx !== -1) snap.databases[idx] = { ...snap.databases[idx], deletedAt: now, updatedAt: now };
      return snap;
    });
  }

  // Saved Views & Activity
  async saveCustomView(view: Omit<SavedCustomView, 'id'>): Promise<SavedCustomView> {
    const created: SavedCustomView = { ...view, id: generateId() };
    await this.commitSnapshot((snap) => {
      snap.savedViews.push(created);
      return snap;
    });
    return created;
  }

  async deleteCustomView(id: string): Promise<void> {
    await this.commitSnapshot((snap) => {
      snap.savedViews = snap.savedViews.filter((v) => v.id !== id);
      return snap;
    });
  }

  async logActivity(entry: Omit<ActivityRecord, 'id' | 'timestamp'>): Promise<ActivityRecord> {
    const created: ActivityRecord = {
      ...entry,
      id: generateId(),
      timestamp: new Date().toISOString(),
    };
    await this.commitSnapshot((snap) => {
      snap.activities = [created, ...snap.activities].slice(0, 250);
      return snap;
    });
    return created;
  }

  // Trash & Restoration
  async restoreEntity(entityType: string, id: string): Promise<void> {
    const now = new Date().toISOString();
    await this.commitSnapshot((snap) => {
      const clearDeleted = <T extends { id: string; deletedAt?: string | null; updatedAt: string }>(
        list: T[],
      ) =>
        list.map((item) =>
          item.id === id ? { ...item, deletedAt: null, updatedAt: now } : item,
        );

      switch (entityType) {
        case 'resource':
          snap.resources = clearDeleted(snap.resources);
          break;
        case 'note':
          snap.notes = clearDeleted(snap.notes);
          break;
        case 'task':
          snap.tasks = clearDeleted(snap.tasks);
          break;
        case 'project':
          snap.projects = clearDeleted(snap.projects);
          break;
        case 'collection':
          snap.collections = clearDeleted(snap.collections);
          break;
        case 'attachment':
          snap.attachments = clearDeleted(snap.attachments);
          break;
        case 'inbox':
          snap.inbox = clearDeleted(snap.inbox);
          break;
        case 'goal':
          snap.goals = clearDeleted(snap.goals);
          break;
        case 'database':
          snap.databases = clearDeleted(snap.databases);
          break;
        case 'learning_track':
          snap.learningTracks = clearDeleted(snap.learningTracks);
          break;
        case 'calendar_event':
          snap.calendarEvents = clearDeleted(snap.calendarEvents);
          break;
      }
      this.pushActivity(snap, 'Restored from Trash', entityType as EntityType, id, id);
      return snap;
    });
  }

  async permanentlyDeleteEntity(entityType: string, id: string): Promise<void> {
    await this.enqueueWrite(async () => {
      const { snapshot } = await this.ensureInitialized();
      const next = structuredClone(snapshot);

      switch (entityType) {
        case 'resource':
          next.resources = next.resources.filter((x) => x.id !== id);
          break;
        case 'note':
          next.notes = next.notes.filter((x) => x.id !== id);
          break;
        case 'task':
          next.tasks = next.tasks.filter((x) => x.id !== id);
          break;
        case 'project':
          next.projects = next.projects.filter((x) => x.id !== id);
          break;
        case 'collection':
          next.collections = next.collections.filter((x) => x.id !== id);
          break;
        case 'attachment':
          next.attachments = next.attachments.filter((x) => x.id !== id);
          await deleteBlobRecord(id);
          break;
        case 'inbox':
          next.inbox = next.inbox.filter((x) => x.id !== id);
          break;
        case 'goal':
          next.goals = next.goals.filter((x) => x.id !== id);
          break;
        case 'database':
          next.databases = next.databases.filter((x) => x.id !== id);
          break;
        case 'learning_track':
          next.learningTracks = next.learningTracks.filter((x) => x.id !== id);
          break;
        case 'calendar_event':
          next.calendarEvents = next.calendarEvents.filter((x) => x.id !== id);
          break;
      }

      await writeWorkspaceRecord('snapshot', next);
    });
  }

  async emptyTrash(): Promise<void> {
    await this.enqueueWrite(async () => {
      const { snapshot } = await this.ensureInitialized();
      const deletedAttachments = snapshot.attachments.filter((a) => Boolean(a.deletedAt));
      for (const att of deletedAttachments) {
        await deleteBlobRecord(att.id);
      }

      const next: WorkspaceSnapshot = {
        ...snapshot,
        inbox: snapshot.inbox.filter((x) => !x.deletedAt),
        resources: snapshot.resources.filter((x) => !x.deletedAt),
        collections: snapshot.collections.filter((x) => !x.deletedAt),
        notes: snapshot.notes.filter((x) => !x.deletedAt),
        attachments: snapshot.attachments.filter((x) => !x.deletedAt),
        tasks: snapshot.tasks.filter((x) => !x.deletedAt),
        projects: snapshot.projects.filter((x) => !x.deletedAt),
        learningTracks: snapshot.learningTracks.filter((x) => !x.deletedAt),
        goals: snapshot.goals.filter((x) => !x.deletedAt),
        calendarEvents: snapshot.calendarEvents.filter((x) => !x.deletedAt),
        databases: snapshot.databases.filter((x) => !x.deletedAt),
      };
      await writeWorkspaceRecord('snapshot', next);
    });
  }

  // Backup & Import
  async exportBackupArchive(): Promise<{ blob: Blob; filename: string }> {
    this.assertNotSimulatedFailure();
    const { snapshot, preferences } = await this.ensureInitialized();
    const blobRecords = await listAllBlobRecords();
    const blobsMap = new Map(blobRecords.map((b) => [b.id, b.blob]));
    const { blob, filename } = await createBackupZipBlob(snapshot, preferences, blobsMap);
    return { blob, filename };
  }

  async parseBackupArchive(file: File): Promise<ParsedBackupArchive> {
    this.assertNotSimulatedFailure();
    return parseAndValidateBackupZip(file);
  }

  async restoreBackupArchive(
    parsed: ParsedBackupArchive,
    mode: RestoreMode,
  ): Promise<RestoreResult> {
    return this.enqueueWrite(async () => {
      const { snapshot, preferences } = await this.ensureInitialized();

      if (mode === 'replace') {
        // Stage and verify all blobs before wiping existing records
        const stagedEntries = Array.from(parsed.blobs.entries());
        await clearAllBlobs();
        for (const [id, blob] of stagedEntries) {
          await writeBlobRecord({
            id,
            blob,
            mimeType: blob.type || 'application/octet-stream',
            sizeBytes: blob.size,
            updatedAt: new Date().toISOString(),
          });
        }
        await writeWorkspaceRecord('snapshot', parsed.workspace);
        await writeWorkspaceRecord('preferences', {
          ...createDefaultPreferences(),
          ...parsed.preferences,
          updatedAt: new Date().toISOString(),
        });
        await writeWorkspaceRecord('meta', {
          initialized: true,
          demoCleanupVersion: DEMO_CLEANUP_VERSION,
          createdAt: new Date().toISOString(),
        });

        const totalRecords =
          parsed.workspace.resources.length +
          parsed.workspace.notes.length +
          parsed.workspace.tasks.length +
          parsed.workspace.projects.length +
          parsed.workspace.collections.length +
          parsed.workspace.learningTracks.length +
          parsed.workspace.goals.length +
          parsed.workspace.databases.length;

        return {
          restoredRecords: totalRecords,
          restoredFiles: stagedEntries.length,
          skippedDuplicates: 0,
          mode,
        };
      }

      // Merge mode: preserve existing records and append non-duplicate IDs/URLs
      let skippedDuplicates = 0;
      let restoredRecords = 0;
      let restoredFiles = 0;

      const mergeById = <T extends { id: string }>(curr: T[], incoming: T[]): T[] => {
        const seen = new Set(curr.map((i) => i.id));
        const additions: T[] = [];
        for (const item of incoming) {
          if (seen.has(item.id)) {
            skippedDuplicates += 1;
          } else {
            additions.push(item);
            restoredRecords += 1;
          }
        }
        return [...curr, ...additions];
      };

      const existingNormalizedUrls = new Set(snapshot.resources.map((r) => r.normalizedUrl));
      const mergedResources = [...snapshot.resources];
      for (const r of parsed.workspace.resources) {
        if (mergedResources.some((m) => m.id === r.id) || existingNormalizedUrls.has(r.normalizedUrl)) {
          skippedDuplicates += 1;
        } else {
          mergedResources.push(r);
          existingNormalizedUrls.add(r.normalizedUrl);
          restoredRecords += 1;
        }
      }

      const merged: WorkspaceSnapshot = {
        schemaVersion: parsed.workspace.schemaVersion,
        inbox: mergeById(snapshot.inbox, parsed.workspace.inbox),
        resources: mergedResources,
        collections: mergeById(snapshot.collections, parsed.workspace.collections),
        tags: mergeById(snapshot.tags, parsed.workspace.tags),
        notes: mergeById(snapshot.notes, parsed.workspace.notes),
        attachments: mergeById(snapshot.attachments, parsed.workspace.attachments),
        tasks: mergeById(snapshot.tasks, parsed.workspace.tasks),
        projects: mergeById(snapshot.projects, parsed.workspace.projects),
        learningTracks: mergeById(snapshot.learningTracks, parsed.workspace.learningTracks),
        learningSessions: mergeById(snapshot.learningSessions, parsed.workspace.learningSessions),
        goals: mergeById(snapshot.goals, parsed.workspace.goals),
        calendarEvents: mergeById(snapshot.calendarEvents, parsed.workspace.calendarEvents),
        focusSessions: mergeById(snapshot.focusSessions, parsed.workspace.focusSessions),
        databases: mergeById(snapshot.databases, parsed.workspace.databases),
        activities: mergeById(snapshot.activities, parsed.workspace.activities),
        savedViews: mergeById(snapshot.savedViews, parsed.workspace.savedViews),
      };

      for (const [id, blob] of parsed.blobs.entries()) {
        const existingBlob = await readBlobRecord(id);
        if (!existingBlob) {
          await writeBlobRecord({
            id,
            blob,
            mimeType: blob.type || 'application/octet-stream',
            sizeBytes: blob.size,
            updatedAt: new Date().toISOString(),
          });
          restoredFiles += 1;
        }
      }

      await writeWorkspaceRecord('snapshot', merged);
      await writeWorkspaceRecord('preferences', {
        ...preferences,
        ...parsed.preferences,
        updatedAt: new Date().toISOString(),
      });

      return {
        restoredRecords,
        restoredFiles,
        skippedDuplicates,
        mode,
      };
    });
  }

  async bulkImportResources(
    items: Array<Omit<Resource, 'id' | 'createdAt' | 'updatedAt'>>,
  ): Promise<{ imported: number; skippedDuplicates: number }> {
    let imported = 0;
    let skippedDuplicates = 0;
    const now = new Date().toISOString();

    await this.commitSnapshot((snap) => {
      const seenUrls = new Set(
        snap.resources.filter((r) => !r.deletedAt).map((r) => r.normalizedUrl),
      );
      for (const item of items) {
        const check = validateSafeUrl(item.url);
        if (!check.valid || !check.url) continue;
        const norm = check.normalizedUrl ?? normalizeUrlForDedupe(check.url);
        if (seenUrls.has(norm)) {
          skippedDuplicates += 1;
          continue;
        }
        seenUrls.add(norm);
        snap.resources.unshift({
          ...item,
          id: generateId(),
          url: check.url,
          normalizedUrl: norm,
          createdAt: now,
          updatedAt: now,
        });
        imported += 1;
      }
      if (imported > 0) {
        this.pushActivity(snap, 'Bulk imported resources', 'resource', 'import', `${imported} resources`);
      }
      return snap;
    });

    return { imported, skippedDuplicates };
  }

  async bulkImportNotes(
    items: Array<Omit<Note, 'id' | 'createdAt' | 'updatedAt'>>,
  ): Promise<{ imported: number }> {
    let imported = 0;
    const now = new Date().toISOString();
    await this.commitSnapshot((snap) => {
      for (const item of items) {
        const safeHtml = sanitizeRichHtml(item.contentHtml || '<p></p>');
        snap.notes.unshift({
          ...item,
          id: generateId(),
          contentHtml: safeHtml,
          plainText: stripHtmlToText(safeHtml),
          createdAt: now,
          updatedAt: now,
        });
        imported += 1;
      }
      if (imported > 0) {
        this.pushActivity(snap, 'Imported Markdown notes', 'note', 'import', `${imported} notes`);
      }
      return snap;
    });
    return { imported };
  }
}

export const workspaceService = new MockWorkspaceService();
