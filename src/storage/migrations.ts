import type { WorkspaceSnapshot } from '@/types/domain';
import type { DashboardWidgetConfig, WorkspacePreferences } from '@/types/settings';

export const CURRENT_SCHEMA_VERSION = 2;

export const DEFAULT_DASHBOARD_WIDGETS: DashboardWidgetConfig[] = [
  { id: 'priorities', title: "Today's Priorities", visible: true, order: 0 },
  { id: 'continue_reading', title: 'Continue Where You Left Off', visible: true, order: 1 },
  { id: 'recent_captures', title: 'Recently Captured Resources', visible: true, order: 2 },
  { id: 'upcoming_schedule', title: 'Upcoming Schedule', visible: true, order: 3 },
  { id: 'progress_summary', title: 'Progress Summary', visible: true, order: 4 },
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
    dashboardWidgets:
      Array.isArray(obj.dashboardWidgets) && obj.dashboardWidgets.length > 0
        ? obj.dashboardWidgets
        : defaults.dashboardWidgets,
    shortcuts: { ...defaults.shortcuts, ...(obj.shortcuts ?? {}) },
    revisionIntervalsDays:
      Array.isArray(obj.revisionIntervalsDays) && obj.revisionIntervalsDays.length > 0
        ? obj.revisionIntervalsDays
        : defaults.revisionIntervalsDays,
    reviewReflections: obj.reviewReflections ?? {},
    pinnedItemRefs: Array.isArray(obj.pinnedItemRefs) ? obj.pinnedItemRefs : [],
  };
}
