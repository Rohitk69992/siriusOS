import type { WorkspaceSnapshot } from '@/types/domain';
import type {
  DashboardWidgetConfig,
  UtilityWidgetConfig,
  WorkspacePreferences,
} from '@/types/settings';

export const CURRENT_SCHEMA_VERSION = 2;

export const DEFAULT_DASHBOARD_WIDGETS: DashboardWidgetConfig[] = [
  { id: 'priorities', title: "Today's Priorities", visible: true, order: 0 },
  { id: 'continue_reading', title: 'Continue Where You Left Off', visible: true, order: 1 },
  { id: 'recent_captures', title: 'Recently Captured Resources', visible: true, order: 2 },
  { id: 'progress_summary', title: 'Progress & Activity', visible: true, order: 3 },
];

export const DEFAULT_UTILITY_WIDGETS: UtilityWidgetConfig[] = [
  { id: 'compact_calendar', title: 'Calendar', visible: true, order: 0, collapsed: false },
  { id: 'upcoming_schedule', title: 'Upcoming Schedule', visible: true, order: 1, collapsed: false },
  { id: 'focus_session', title: 'Focus Session', visible: true, order: 2, collapsed: false },
  { id: 'scratchpad', title: 'Scratchpad', visible: true, order: 3, collapsed: false },
  { id: 'pinned_items', title: 'Pinned Items', visible: true, order: 4, collapsed: false },
  { id: 'recent_files', title: 'Recent Files', visible: false, order: 5, collapsed: false },
];

export const DEFAULT_SHORTCUTS: Record<string, string> = {
  commandPalette: 'ctrl+k',
  quickCapture: 'ctrl+shift+k',
  toggleInspector: 'ctrl+i',
  toggleSidebar: 'ctrl+b',
  newNote: 'alt+n',
  newTask: 'alt+t',
  focusMode: 'alt+f',
};

export function createEmptySnapshot(): WorkspaceSnapshot {
  return {
    schemaVersion: CURRENT_SCHEMA_VERSION,
    inbox: [],
    resources: [],
    collections: [],
    tags: [],
    notes: [],
    attachments: [],
    tasks: [],
    projects: [],
    learningTracks: [],
    learningSessions: [],
    goals: [],
    calendarEvents: [],
    focusSessions: [],
    databases: [],
    activities: [],
    savedViews: [],
  };
}

export function createDefaultPreferences(): WorkspacePreferences {
  return {
    ownerName: '',
    theme: 'dark',
    density: 'default',
    textScale: 'md',
    reducedMotion: false,
    motionPreference: 'full',
    ambientEffects: true,
    interactive3d: true,
    performanceMode: false,
    sidebarCollapsed: false,
    sidebarCompact: false,
    sidebarWidth: 236,
    collapsedSidebarGroups: {},
    defaultResourceView: 'list',
    defaultCollectionId: null,
    timezone: 'Asia/Kolkata',
    dateFormat: 'DD MMM YYYY',
    dashboardWidgets: DEFAULT_DASHBOARD_WIDGETS.map((w) => ({ ...w })),
    utilityRailCollapsed: false,
    utilityRailWidth: 312,
    utilityRailWidgets: DEFAULT_UTILITY_WIDGETS.map((w) => ({ ...w })),
    quickScratchpad: '',
    quickScratchpadUpdatedAt: null,
    pinnedItemRefs: [],
    shortcuts: { ...DEFAULT_SHORTCUTS },
    revisionIntervalsDays: [1, 3, 7, 14, 30],
    reviewReflections: {},
    updatedAt: new Date().toISOString(),
  };
}

/**
 * Migrates any stored workspace snapshot (v0, v1, or partial backup) to CURRENT_SCHEMA_VERSION.
 */
export function migrateWorkspaceSnapshot(raw: unknown): WorkspaceSnapshot {
  const empty = createEmptySnapshot();
  if (!raw || typeof raw !== 'object') {
    return empty;
  }
  const obj = raw as Partial<WorkspaceSnapshot> & { schemaVersion?: number };

  const migrated: WorkspaceSnapshot = {
    schemaVersion: CURRENT_SCHEMA_VERSION,
    inbox: Array.isArray(obj.inbox) ? obj.inbox : [],
    resources: Array.isArray(obj.resources) ? obj.resources : [],
    collections: Array.isArray(obj.collections) ? obj.collections : [],
    tags: Array.isArray(obj.tags) ? obj.tags : [],
    notes: Array.isArray(obj.notes)
      ? obj.notes.map((n) => ({
          ...n,
          revisions: Array.isArray(n.revisions) ? n.revisions : [],
          linkedNoteIds: Array.isArray(n.linkedNoteIds) ? n.linkedNoteIds : [],
          linkedResourceIds: Array.isArray(n.linkedResourceIds) ? n.linkedResourceIds : [],
          linkedProjectIds: Array.isArray(n.linkedProjectIds) ? n.linkedProjectIds : [],
          linkedTopicIds: Array.isArray(n.linkedTopicIds) ? n.linkedTopicIds : [],
          attachmentIds: Array.isArray(n.attachmentIds) ? n.attachmentIds : [],
        }))
      : [],
    attachments: Array.isArray(obj.attachments) ? obj.attachments : [],
    tasks: Array.isArray(obj.tasks)
      ? obj.tasks.map((t) => ({
          ...t,
          subtasks: Array.isArray(t.subtasks) ? t.subtasks : [],
          dependencyIds: Array.isArray(t.dependencyIds) ? t.dependencyIds : [],
          resourceIds: Array.isArray(t.resourceIds) ? t.resourceIds : [],
          noteIds: Array.isArray(t.noteIds) ? t.noteIds : [],
          tagIds: Array.isArray(t.tagIds) ? t.tagIds : [],
          pinnedToday: Boolean(t.pinnedToday),
        }))
      : [],
    projects: Array.isArray(obj.projects)
      ? obj.projects.map((p) => ({
          ...p,
          milestones: Array.isArray(p.milestones) ? p.milestones : [],
          logs: Array.isArray(p.logs) ? p.logs : [],
          experiments: Array.isArray(p.experiments) ? p.experiments : [],
          resourceIds: Array.isArray(p.resourceIds) ? p.resourceIds : [],
          noteIds: Array.isArray(p.noteIds) ? p.noteIds : [],
          attachmentIds: Array.isArray(p.attachmentIds) ? p.attachmentIds : [],
        }))
      : [],
    learningTracks: Array.isArray(obj.learningTracks) ? obj.learningTracks : [],
    learningSessions: Array.isArray(obj.learningSessions) ? obj.learningSessions : [],
    goals: Array.isArray(obj.goals) ? obj.goals : [],
    calendarEvents: Array.isArray(obj.calendarEvents) ? obj.calendarEvents : [],
    focusSessions: Array.isArray(obj.focusSessions) ? obj.focusSessions : [],
    databases: Array.isArray(obj.databases) ? obj.databases : [],
    activities: Array.isArray(obj.activities) ? obj.activities : [],
    savedViews: Array.isArray(obj.savedViews) ? obj.savedViews : [],
  };

  return migrated;
}

export function migratePreferences(raw: unknown): WorkspacePreferences {
  const defaults = createDefaultPreferences();
  if (!raw || typeof raw !== 'object') return defaults;
  const obj = raw as Partial<WorkspacePreferences>;
  return {
    ...defaults,
    ...obj,
    motionPreference:
      obj.motionPreference ?? (obj.reducedMotion ? 'reduced' : defaults.motionPreference),
    ambientEffects: obj.ambientEffects ?? defaults.ambientEffects,
    interactive3d: obj.interactive3d ?? defaults.interactive3d,
    performanceMode: obj.performanceMode ?? defaults.performanceMode,
    dashboardWidgets: (() => {
      if (!Array.isArray(obj.dashboardWidgets) || obj.dashboardWidgets.length === 0) {
        return defaults.dashboardWidgets;
      }
      // On first migration to hybrid layout (no utilityRailWidgets yet), move upcoming_schedule out to UtilityRail cleanly
      if (!obj.utilityRailWidgets) {
        const filtered = obj.dashboardWidgets.filter((w) => w.id !== 'upcoming_schedule');
        return (filtered.length > 0 ? filtered : defaults.dashboardWidgets).map((w, idx) => ({
          ...w,
          order: idx,
        }));
      }
      return obj.dashboardWidgets;
    })(),
    utilityRailCollapsed: obj.utilityRailCollapsed ?? defaults.utilityRailCollapsed,
    utilityRailWidth:
      typeof obj.utilityRailWidth === 'number'
        ? Math.max(272, Math.min(380, obj.utilityRailWidth))
        : defaults.utilityRailWidth,
    utilityRailWidgets: (() => {
      if (!Array.isArray(obj.utilityRailWidgets) || obj.utilityRailWidgets.length === 0) {
        return defaults.utilityRailWidgets!;
      }
      const existingIds = new Set(obj.utilityRailWidgets.map((w) => w.id));
      const merged = [...obj.utilityRailWidgets];
      for (const def of defaults.utilityRailWidgets!) {
        if (!existingIds.has(def.id)) {
          merged.push({ ...def, order: merged.length });
        }
      }
      return merged;
    })(),
    quickScratchpad: typeof obj.quickScratchpad === 'string' ? obj.quickScratchpad : '',
    quickScratchpadUpdatedAt: obj.quickScratchpadUpdatedAt ?? null,
    shortcuts: { ...defaults.shortcuts, ...(obj.shortcuts ?? {}) },
    revisionIntervalsDays:
      Array.isArray(obj.revisionIntervalsDays) && obj.revisionIntervalsDays.length > 0
        ? obj.revisionIntervalsDays
        : defaults.revisionIntervalsDays,
    reviewReflections: obj.reviewReflections ?? {},
    pinnedItemRefs: Array.isArray(obj.pinnedItemRefs) ? obj.pinnedItemRefs : [],
  };
}
