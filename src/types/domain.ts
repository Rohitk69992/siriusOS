export type EntityType =
  | 'resource'
  | 'note'
  | 'task'
  | 'project'
  | 'collection'
  | 'attachment'
  | 'learning_track'
  | 'learning_topic'
  | 'goal'
  | 'database'
  | 'calendar_event'
  | 'inbox';

export type Priority = 'urgent' | 'high' | 'medium' | 'low' | 'none';

export type ResourceContentType =
  | 'youtube'
  | 'linkedin'
  | 'github'
  | 'article'
  | 'blog'
  | 'paper'
  | 'course'
  | 'documentation'
  | 'website'
  | 'pdf'
  | 'image'
  | 'other';

export type SourcePlatform =
  | 'youtube'
  | 'linkedin'
  | 'github'
  | 'arxiv'
  | 'medium'
  | 'substack'
  | 'docs'
  | 'local'
  | 'web';

export type ResourceStatus =
  | 'unread'
  | 'in_progress'
  | 'completed'
  | 'reference'
  | 'archived';

export type TaskStatus =
  | 'backlog'
  | 'todo'
  | 'in_progress'
  | 'in_review'
  | 'done';

export type ProjectCategory = 'software' | 'research' | 'academic' | 'personal';
export type ProjectStatus = 'planning' | 'active' | 'on_hold' | 'completed' | 'archived';

export type CompetencyLevel = 0 | 1 | 2 | 3 | 4 | 5;

export interface BaseEntity {
  id: string;
  createdAt: string;
  updatedAt: string;
  archivedAt?: string | null;
  deletedAt?: string | null;
  isDemo?: boolean;
}

export interface InboxItem extends BaseEntity {
  kind: 'url' | 'note' | 'task_idea' | 'file_ref' | 'text';
  title: string;
  content: string;
  url?: string;
  sourcePlatform?: SourcePlatform;
  status: 'unprocessed' | 'processed';
  attachmentId?: string | null;
  convertedTo?: {
    type: 'resource' | 'note' | 'task';
    id: string;
  } | null;
}

export interface Resource extends BaseEntity {
  title: string;
  url: string;
  normalizedUrl: string;
  contentType: ResourceContentType;
  sourcePlatform: SourcePlatform;
  description: string;
  personalNotes: string;
  keyTakeaways: string;
  reasonForSaving: string;
  collectionId: string | null;
  tagIds: string[];
  priority: Priority;
  status: ResourceStatus;
  estimatedMinutes?: number;
  lastOpenedAt?: string | null;
  favorite: boolean;
  pinned: boolean;
  relatedNoteIds: string[];
  relatedTaskIds: string[];
  relatedProjectIds: string[];
  relatedTopicIds: string[];
  attachmentIds: string[];
}

export interface Collection extends BaseEntity {
  name: string;
  description: string;
  icon: string;
  color?: string;
  parentId: string | null;
  favorite: boolean;
  sortOrder: number;
}

export interface Tag {
  id: string;
  name: string;
  color?: string;
  createdAt: string;
  updatedAt: string;
  isDemo?: boolean;
}

export interface NoteRevision {
  id: string;
  timestamp: string;
  summary: string;
  title: string;
  contentHtml: string;
}

export interface Note extends BaseEntity {
  title: string;
  contentHtml: string;
  plainText: string;
  parentId: string | null;
  sortOrder: number;
  icon?: string;
  collectionId: string | null;
  tagIds: string[];
  linkedNoteIds: string[];
  linkedResourceIds: string[];
  linkedProjectIds: string[];
  linkedTopicIds: string[];
  attachmentIds: string[];
  revisions: NoteRevision[];
  favorite: boolean;
  pinned: boolean;
  lastOpenedAt?: string | null;
}

export type FileKind =
  | 'pdf'
  | 'image'
  | 'markdown'
  | 'text'
  | 'doc'
  | 'presentation'
  | 'spreadsheet'
  | 'other';

export interface Attachment extends BaseEntity {
  name: string;
  originalName: string;
  mimeType: string;
  sizeBytes: number;
  fileKind: FileKind;
  contentHash: string;
  collectionId: string | null;
  tagIds: string[];
  lastReadPage?: number;
  totalPages?: number;
  readingProgressPct?: number;
  extractedTextSnippet?: string;
  favorite: boolean;
  lastOpenedAt?: string | null;
}

export interface Subtask {
  id: string;
  title: string;
  completed: boolean;
}

export interface RecurrenceConfig {
  frequency: 'daily' | 'weekly' | 'monthly';
  interval: number;
  daysOfWeek?: number[];
  lastGeneratedDate?: string | null;
  endDate?: string | null;
}

export interface Task extends BaseEntity {
  title: string;
  description: string;
  status: TaskStatus;
  priority: Priority;
  dueDate?: string | null;
  scheduledDate?: string | null;
  completedAt?: string | null;
  estimatedMinutes?: number;
  actualMinutes?: number;
  subtasks: Subtask[];
  dependencyIds: string[];
  projectId: string | null;
  goalId: string | null;
  learningTopicId: string | null;
  resourceIds: string[];
  noteIds: string[];
  tagIds: string[];
  recurrence?: RecurrenceConfig | null;
  pinnedToday: boolean;
  sortOrder: number;
}

export interface Milestone {
  id: string;
  title: string;
  description?: string;
  targetDate?: string | null;
  completed: boolean;
  completedAt?: string | null;
}

export interface ProjectLogEntry {
  id: string;
  timestamp: string;
  title: string;
  content: string;
}

export interface ProjectExperiment {
  id: string;
  title: string;
  hypothesis: string;
  outcome: string;
  status: 'planned' | 'running' | 'validated' | 'rejected';
  createdAt: string;
}

export interface Project extends BaseEntity {
  name: string;
  category: ProjectCategory;
  description: string;
  objective: string;
  status: ProjectStatus;
  startDate?: string | null;
  targetDate?: string | null;
  progressMode: 'tasks' | 'milestones' | 'manual';
  manualProgressPct?: number;
  milestones: Milestone[];
  resourceIds: string[];
  noteIds: string[];
  attachmentIds: string[];
  logs: ProjectLogEntry[];
  experiments: ProjectExperiment[];
  favorite: boolean;
  pinned: boolean;
}

export interface LearningActivity {
  id: string;
  title: string;
  kind: 'video' | 'reading' | 'exercise' | 'project' | 'notes';
  completed: boolean;
  resourceId?: string | null;
  noteId?: string | null;
  estimatedMinutes?: number;
}

export interface PracticeQuestion {
  id: string;
  prompt: string;
  answer: string;
  difficulty: 'easy' | 'medium' | 'hard';
}

export interface RevisionAttempt {
  id: string;
  timestamp: string;
  confidence: 1 | 2 | 3 | 4 | 5;
  notes: string;
  nextDate: string;
}

export interface LearningTopic {
  id: string;
  trackId: string;
  moduleId: string;
  title: string;
  description: string;
  completed: boolean;
  competencyLevel: CompetencyLevel;
  resourceIds: string[];
  noteIds: string[];
  activities: LearningActivity[];
  nextRevisionDate?: string | null;
  revisionIntervalDays?: number;
  lastRevisedAt?: string | null;
  recallConfidence?: 1 | 2 | 3 | 4 | 5;
  practiceQuestions: PracticeQuestion[];
  revisionHistory: RevisionAttempt[];
}

export interface LearningModule {
  id: string;
  title: string;
  description: string;
  sortOrder: number;
  topics: LearningTopic[];
}

export interface LearningTrack extends BaseEntity {
  name: string;
  description: string;
  objective: string;
  targetDate?: string | null;
  prerequisiteTrackIds: string[];
  modules: LearningModule[];
  resourceIds: string[];
  noteIds: string[];
  favorite: boolean;
}

export interface LearningSession {
  id: string;
  trackId: string;
  topicId: string;
  startTime: string;
  endTime: string;
  durationMinutes: number;
  objective: string;
  summary: string;
  understood: string;
  doubts: string;
  nextAction: string;
  createdAt: string;
  updatedAt: string;
  isDemo?: boolean;
}

export type GoalHorizon = 'long_term' | 'yearly' | 'quarterly' | 'monthly' | 'weekly';
export type GoalStatus = 'not_started' | 'in_progress' | 'at_risk' | 'completed' | 'archived';

export interface Goal extends BaseEntity {
  title: string;
  description: string;
  horizon: GoalHorizon;
  status: GoalStatus;
  parentGoalId?: string | null;
  targetDate?: string | null;
  progressMode: 'tasks' | 'milestones' | 'manual';
  manualProgressPct?: number;
  milestones: Milestone[];
  projectIds: string[];
  trackIds: string[];
}

export interface CalendarEvent extends BaseEntity {
  title: string;
  description: string;
  date: string; // YYYY-MM-DD
  startTime?: string; // HH:mm
  endTime?: string; // HH:mm
  allDay: boolean;
  category: 'personal' | 'academic' | 'project' | 'revision' | 'deadline';
  linkedEntity?: {
    type: EntityType;
    id: string;
  } | null;
}

export interface FocusSession {
  id: string;
  title: string;
  focusDurationMinutes: number;
  breakDurationMinutes: number;
  startedAt: string;
  endedAt: string;
  elapsedSeconds: number;
  status: 'completed' | 'ended_early';
  taskId?: string | null;
  topicId?: string | null;
  notes?: string;
  createdAt: string;
  isDemo?: boolean;
}

export type DatabasePropertyType =
  | 'text'
  | 'long_text'
  | 'number'
  | 'date'
  | 'checkbox'
  | 'select'
  | 'multi_select'
  | 'url'
  | 'status'
  | 'relation'
  | 'file';

export interface DatabaseProperty {
  id: string;
  name: string;
  type: DatabasePropertyType;
  options?: string[];
  relationTarget?: 'resources' | 'notes' | 'tasks' | 'projects';
  width?: number;
}

export type DatabaseCellValue = string | number | boolean | string[] | null;

export interface DatabaseRecord {
  id: string;
  values: Record<string, DatabaseCellValue>;
  createdAt: string;
  updatedAt: string;
}

export interface DatabaseViewConfig {
  id: string;
  name: string;
  type: 'table' | 'gallery' | 'board';
  groupByPropertyId?: string;
  sortByPropertyId?: string;
  sortDir?: 'asc' | 'desc';
  filterText?: string;
}

export interface CustomDatabase extends BaseEntity {
  name: string;
  description: string;
  icon: string;
  properties: DatabaseProperty[];
  records: DatabaseRecord[];
  views: DatabaseViewConfig[];
  favorite: boolean;
}

export interface ActivityRecord {
  id: string;
  action: string;
  entityType: EntityType;
  entityId: string;
  entityTitle: string;
  timestamp: string;
  details?: string;
  isDemo?: boolean;
}

export interface SavedCustomView {
  id: string;
  module: 'resources' | 'tasks';
  name: string;
  filters: Record<string, unknown>;
  sortBy?: string;
  sortDir?: 'asc' | 'desc';
  viewMode?: string;
}

export interface WorkspaceSnapshot {
  schemaVersion: number;
  inbox: InboxItem[];
  resources: Resource[];
  collections: Collection[];
  tags: Tag[];
  notes: Note[];
  attachments: Attachment[];
  tasks: Task[];
  projects: Project[];
  learningTracks: LearningTrack[];
  learningSessions: LearningSession[];
  goals: Goal[];
  calendarEvents: CalendarEvent[];
  focusSessions: FocusSession[];
  databases: CustomDatabase[];
  activities: ActivityRecord[];
  savedViews: SavedCustomView[];
}
