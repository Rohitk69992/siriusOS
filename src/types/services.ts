import type {
  ActivityRecord,
  Attachment,
  CalendarEvent,
  Collection,
  CustomDatabase,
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
} from './domain';
import type { ParsedBackupArchive, RestoreMode, RestoreResult } from './backup';
import type { WorkspacePreferences } from './settings';

export interface WorkspaceServiceContract {
  getSnapshot(): Promise<WorkspaceSnapshot>;
  getPreferences(): Promise<WorkspacePreferences>;
  updatePreferences(patch: Partial<WorkspacePreferences>): Promise<WorkspacePreferences>;

  // Workspace lifecycle
  resetWorkspace(): Promise<WorkspaceSnapshot>;

  // Inbox
  createInboxItem(item: Omit<InboxItem, 'id' | 'createdAt' | 'updatedAt'>): Promise<InboxItem>;
  updateInboxItem(id: string, patch: Partial<InboxItem>): Promise<InboxItem>;
  softDeleteInboxItem(id: string): Promise<void>;

  // Resources
  createResource(input: Omit<Resource, 'id' | 'createdAt' | 'updatedAt'>): Promise<Resource>;
  updateResource(id: string, patch: Partial<Resource>): Promise<Resource>;
  softDeleteResource(id: string): Promise<void>;

  // Collections & Tags
  createCollection(input: Omit<Collection, 'id' | 'createdAt' | 'updatedAt'>): Promise<Collection>;
  updateCollection(id: string, patch: Partial<Collection>): Promise<Collection>;
  softDeleteCollection(id: string): Promise<void>;
  createTag(name: string, color?: string): Promise<Tag>;
  deleteTag(id: string): Promise<void>;

  // Notes
  createNote(input: Omit<Note, 'id' | 'createdAt' | 'updatedAt'>): Promise<Note>;
  updateNote(
    id: string,
    patch: Partial<Note>,
    options?: { recordRevision?: boolean; revisionSummary?: string },
  ): Promise<Note>;
  softDeleteNote(id: string): Promise<void>;

  // Library / Attachments
  uploadFile(
    file: File,
    options?: { collectionId?: string | null; tagIds?: string[] },
  ): Promise<{ attachment: Attachment; duplicateOf?: Attachment }>;
  updateAttachment(id: string, patch: Partial<Attachment>): Promise<Attachment>;
  getAttachmentBlob(id: string): Promise<Blob | null>;
  softDeleteAttachment(id: string): Promise<void>;

  // Tasks
  createTask(input: Omit<Task, 'id' | 'createdAt' | 'updatedAt'>): Promise<Task>;
  updateTask(id: string, patch: Partial<Task>): Promise<Task>;
  softDeleteTask(id: string): Promise<void>;
  runRecurrenceCheck(referenceDate?: string): Promise<Task[]>;

  // Projects
  createProject(input: Omit<Project, 'id' | 'createdAt' | 'updatedAt'>): Promise<Project>;
  updateProject(id: string, patch: Partial<Project>): Promise<Project>;
  softDeleteProject(id: string): Promise<void>;

  // Learning OS & Sessions
  createLearningTrack(
    input: Omit<LearningTrack, 'id' | 'createdAt' | 'updatedAt'>,
  ): Promise<LearningTrack>;
  updateLearningTrack(id: string, patch: Partial<LearningTrack>): Promise<LearningTrack>;
  softDeleteLearningTrack(id: string): Promise<void>;
  createLearningSession(
    input: Omit<LearningSession, 'id' | 'createdAt' | 'updatedAt'>,
  ): Promise<LearningSession>;

  // Goals
  createGoal(input: Omit<Goal, 'id' | 'createdAt' | 'updatedAt'>): Promise<Goal>;
  updateGoal(id: string, patch: Partial<Goal>): Promise<Goal>;
  softDeleteGoal(id: string): Promise<void>;

  // Calendar
  createCalendarEvent(
    input: Omit<CalendarEvent, 'id' | 'createdAt' | 'updatedAt'>,
  ): Promise<CalendarEvent>;
  updateCalendarEvent(id: string, patch: Partial<CalendarEvent>): Promise<CalendarEvent>;
  softDeleteCalendarEvent(id: string): Promise<void>;

  // Focus
  recordFocusSession(input: Omit<FocusSession, 'id' | 'createdAt'>): Promise<FocusSession>;

  // Custom Databases
  createDatabase(
    input: Omit<CustomDatabase, 'id' | 'createdAt' | 'updatedAt'>,
  ): Promise<CustomDatabase>;
  updateDatabase(id: string, patch: Partial<CustomDatabase>): Promise<CustomDatabase>;
  softDeleteDatabase(id: string): Promise<void>;

  // Saved Views & Activity
  saveCustomView(view: Omit<SavedCustomView, 'id'>): Promise<SavedCustomView>;
  deleteCustomView(id: string): Promise<void>;
  logActivity(entry: Omit<ActivityRecord, 'id' | 'timestamp'>): Promise<ActivityRecord>;

  // Trash & Restoration
  restoreEntity(entityType: string, id: string): Promise<void>;
  permanentlyDeleteEntity(entityType: string, id: string): Promise<void>;
  emptyTrash(): Promise<void>;

  // Backup & Import
  exportBackupArchive(): Promise<{ blob: Blob; filename: string }>;
  parseBackupArchive(file: File): Promise<ParsedBackupArchive>;
  restoreBackupArchive(parsed: ParsedBackupArchive, mode: RestoreMode): Promise<RestoreResult>;
  bulkImportResources(
    items: Array<Omit<Resource, 'id' | 'createdAt' | 'updatedAt'>>,
  ): Promise<{ imported: number; skippedDuplicates: number }>;
  bulkImportNotes(
    items: Array<Omit<Note, 'id' | 'createdAt' | 'updatedAt'>>,
  ): Promise<{ imported: number }>;
}
