import type {
  EntityType,
  Priority,
  ResourceContentType,
  ResourceStatus,
  SourcePlatform,
  TaskStatus,
} from './domain';

export type ThemeMode = 'dark' | 'light' | 'system';
export type MotionPreference = 'full' | 'reduced' | 'off';
export type DensityMode = 'compact' | 'default' | 'comfortable';
export type TextScale = 'sm' | 'md' | 'lg';
export type ResourceViewMode = 'list' | 'table' | 'gallery' | 'kanban';
export type DateFormatOption = 'YYYY-MM-DD' | 'DD MMM YYYY' | 'MMM D, YYYY';

export type UtilityWidgetId =
  | 'compact_calendar'
  | 'upcoming_schedule'
  | 'focus_session'
  | 'scratchpad'
  | 'pinned_items'
  | 'recent_files';

export interface UtilityWidgetConfig {
  id: UtilityWidgetId;
  title: string;
  visible: boolean;
  order: number;
  collapsed?: boolean;
}

export interface DashboardWidgetConfig {
  id:
    | 'priorities'
    | 'continue_reading'
    | 'recent_captures'
    | 'upcoming_schedule'
    | 'progress_summary';
  title: string;
  visible: boolean;
  order: number;
}

export interface ReviewEntry {
  periodKey: string;
  periodType: 'weekly' | 'monthly';
  observations: string;
  nextPriorities: string;
  updatedAt: string;
}

export interface WorkspacePreferences {
  ownerName: string;
  theme: ThemeMode;
  density: DensityMode;
  textScale: TextScale;
  reducedMotion: boolean;
  motionPreference?: MotionPreference;
  ambientEffects?: boolean;
  interactive3d?: boolean;
  performanceMode?: boolean;
  sidebarCollapsed: boolean;
  sidebarCompact: boolean;
  sidebarWidth?: number;
  collapsedSidebarGroups?: Record<string, boolean>;
  defaultResourceView: ResourceViewMode;
  defaultCollectionId: string | null;
  timezone: string;
  dateFormat: DateFormatOption;
  dashboardWidgets: DashboardWidgetConfig[];
  utilityRailCollapsed?: boolean;
  utilityRailWidth?: number;
  utilityRailWidgets?: UtilityWidgetConfig[];
  quickScratchpad?: string;
  quickScratchpadUpdatedAt?: string | null;
  pinnedItemRefs: Array<{ type: EntityType; id: string }>;
  shortcuts: Record<string, string>;
  revisionIntervalsDays: number[];
  reviewReflections: Record<string, ReviewEntry>;
  updatedAt: string;
}

export interface ResourceFilters {
  search: string;
  collectionId: string | 'all' | 'unassigned';
  tagId: string | 'all';
  platform: SourcePlatform | 'all';
  contentType: ResourceContentType | 'all';
  priority: Priority | 'all';
  status: ResourceStatus | 'all';
  projectId: string | 'all';
  favoriteOnly: boolean;
  dateRange: 'all' | '7d' | '30d' | '90d';
  sortBy: 'updatedAt' | 'createdAt' | 'title' | 'priority' | 'lastOpenedAt';
  sortDir: 'asc' | 'desc';
}

export interface TaskFilters {
  search: string;
  view: 'today' | 'upcoming' | 'overdue' | 'backlog' | 'all' | 'completed' | 'recurring' | 'kanban';
  priority: Priority | 'all';
  projectId: string | 'all';
  status: TaskStatus | 'all';
  sortBy: 'dueDate' | 'priority' | 'updatedAt' | 'title' | 'sortOrder';
  sortDir: 'asc' | 'desc';
}
