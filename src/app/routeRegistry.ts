import {
  Activity,
  BarChart3,
  BookMarked,
  Calendar,
  CalendarCheck2,
  CheckSquare,
  Compass,
  Database,
  FileText,
  FolderKanban,
  Gauge,
  GraduationCap,
  HardDrive,
  Home,
  Inbox,
  Library,
  Network,
  RefreshCw,
  Settings,
  Star,
  Target,
  Timer,
  Trash2,
  type LucideIcon,
} from 'lucide-react';
import type { WorkspaceSnapshot } from '@/types/domain';

export type NavGroupId =
  | 'workspace'
  | 'knowledge'
  | 'execution'
  | 'learning'
  | 'insights'
  | 'system';

export type ContextRailCapability =
  | 'none'
  | 'home'
  | 'inbox'
  | 'today'
  | 'notes'
  | 'vault'
  | 'library'
  | 'graph'
  | 'tasks'
  | 'projects'
  | 'calendar'
  | 'focus'
  | 'learning';

export interface RouteModuleConfig {
  id: string;
  to: string;
  label: string;
  group: NavGroupId;
  groupLabel: string;
  icon: LucideIcon;
  matchPrefixes?: string[];
  keywords?: string[];
  contextCapability: ContextRailCapability;
  wideLayout?: boolean;
}

export const NAV_GROUP_LABELS: Record<NavGroupId, string> = {
  workspace: 'Workspace',
  knowledge: 'Knowledge',
  execution: 'Execution',
  learning: 'Learning & Growth',
  insights: 'Insights',
  system: 'System',
};

export const NAV_GROUP_ORDER: NavGroupId[] = [
  'workspace',
  'knowledge',
  'execution',
  'learning',
  'insights',
  'system',
];

/**
 * Single centralized route and module configuration backing the Floating Navigation Dock,
 * TopBar breadcrumb resolver, Command Palette navigation commands, and Dynamic Context Rail.
 */
export const ROUTE_REGISTRY: RouteModuleConfig[] = [
  // Workspace
  {
    id: 'home',
    to: '/',
    label: 'Home',
    group: 'workspace',
    groupLabel: NAV_GROUP_LABELS.workspace,
    icon: Home,
    keywords: ['dashboard', 'command centre', 'overview', 'celestial'],
    contextCapability: 'home',
    wideLayout: true,
  },
  {
    id: 'inbox',
    to: '/inbox',
    label: 'Inbox',
    group: 'workspace',
    groupLabel: NAV_GROUP_LABELS.workspace,
    icon: Inbox,
    keywords: ['capture', 'triage', 'unprocessed'],
    contextCapability: 'inbox',
    wideLayout: true,
  },
  {
    id: 'today',
    to: '/today',
    label: 'Today',
    group: 'workspace',
    groupLabel: NAV_GROUP_LABELS.workspace,
    icon: Compass,
    keywords: ['daily', 'agenda', 'schedule'],
    contextCapability: 'today',
    wideLayout: true,
  },
  {
    id: 'favorites',
    to: '/favorites',
    label: 'Favorites',
    group: 'workspace',
    groupLabel: NAV_GROUP_LABELS.workspace,
    icon: Star,
    keywords: ['starred', 'bookmarks'],
    contextCapability: 'none',
    wideLayout: true,
  },
  {
    id: 'activity',
    to: '/activity',
    label: 'Recent Activity',
    group: 'workspace',
    groupLabel: NAV_GROUP_LABELS.workspace,
    icon: Activity,
    keywords: ['audit', 'history', 'timeline'],
    contextCapability: 'none',
    wideLayout: true,
  },

  // Knowledge
  {
    id: 'vault',
    to: '/knowledge/vault',
    label: 'Knowledge Vault',
    group: 'knowledge',
    groupLabel: NAV_GROUP_LABELS.knowledge,
    icon: BookMarked,
    matchPrefixes: ['/knowledge/vault'],
    keywords: ['resources', 'links', 'articles', 'papers'],
    contextCapability: 'vault',
    wideLayout: true,
  },
  {
    id: 'notes',
    to: '/knowledge/notes',
    label: 'Notes',
    group: 'knowledge',
    groupLabel: NAV_GROUP_LABELS.knowledge,
    icon: FileText,
    matchPrefixes: ['/knowledge/notes'],
    keywords: ['editor', 'writing', 'markdown', 'latex', 'math'],
    contextCapability: 'notes',
    wideLayout: true,
  },
  {
    id: 'library',
    to: '/knowledge/library',
    label: 'Digital Library',
    group: 'knowledge',
    groupLabel: NAV_GROUP_LABELS.knowledge,
    icon: Library,
    keywords: ['pdf', 'books', 'files', 'documents', 'attachments'],
    contextCapability: 'library',
    wideLayout: true,
  },
  {
    id: 'graph',
    to: '/knowledge/graph',
    label: 'Knowledge Graph',
    group: 'knowledge',
    groupLabel: NAV_GROUP_LABELS.knowledge,
    icon: Network,
    keywords: ['network', 'universe', '3d', 'backlinks'],
    contextCapability: 'graph',
    wideLayout: true,
  },
  {
    id: 'databases',
    to: '/knowledge/databases',
    label: 'Custom Databases',
    group: 'knowledge',
    groupLabel: NAV_GROUP_LABELS.knowledge,
    icon: Database,
    keywords: ['tables', 'schema', 'records'],
    contextCapability: 'none',
    wideLayout: true,
  },

  // Execution
  {
    id: 'tasks',
    to: '/execution/tasks',
    label: 'Tasks',
    group: 'execution',
    groupLabel: NAV_GROUP_LABELS.execution,
    icon: CheckSquare,
    keywords: ['todos', 'kanban', 'execution'],
    contextCapability: 'tasks',
    wideLayout: true,
  },
  {
    id: 'projects',
    to: '/execution/projects',
    label: 'Projects',
    group: 'execution',
    groupLabel: NAV_GROUP_LABELS.execution,
    icon: FolderKanban,
    matchPrefixes: ['/execution/projects'],
    keywords: ['milestones', 'roadmap'],
    contextCapability: 'projects',
    wideLayout: true,
  },
  {
    id: 'calendar',
    to: '/execution/calendar',
    label: 'Calendar',
    group: 'execution',
    groupLabel: NAV_GROUP_LABELS.execution,
    icon: Calendar,
    keywords: ['dates', 'events', 'schedule'],
    contextCapability: 'calendar',
    wideLayout: true,
  },
  {
    id: 'focus',
    to: '/execution/focus',
    label: 'Focus Sessions',
    group: 'execution',
    groupLabel: NAV_GROUP_LABELS.execution,
    icon: Timer,
    keywords: ['pomodoro', 'timer', 'deep work'],
    contextCapability: 'focus',
    wideLayout: true,
  },

  // Learning & Growth
  {
    id: 'learning',
    to: '/learning',
    label: 'Learning OS',
    group: 'learning',
    groupLabel: NAV_GROUP_LABELS.learning,
    icon: GraduationCap,
    keywords: ['tracks', 'study', 'syllabus', 'topics'],
    contextCapability: 'learning',
    wideLayout: true,
  },
  {
    id: 'revision',
    to: '/learning/revision',
    label: 'Revision Centre',
    group: 'learning',
    groupLabel: NAV_GROUP_LABELS.learning,
    icon: RefreshCw,
    keywords: ['spaced repetition', 'recall', 'due'],
    contextCapability: 'learning',
    wideLayout: true,
  },
  {
    id: 'skills',
    to: '/learning/skills',
    label: 'Skills',
    group: 'learning',
    groupLabel: NAV_GROUP_LABELS.learning,
    icon: Gauge,
    keywords: ['competency', 'mastery'],
    contextCapability: 'learning',
    wideLayout: true,
  },
  {
    id: 'goals',
    to: '/learning/goals',
    label: 'Goals & Roadmaps',
    group: 'learning',
    groupLabel: NAV_GROUP_LABELS.learning,
    icon: Target,
    keywords: ['okrs', 'targets', 'objectives'],
    contextCapability: 'learning',
    wideLayout: true,
  },

  // Insights
  {
    id: 'analytics',
    to: '/insights/analytics',
    label: 'Analytics',
    group: 'insights',
    groupLabel: NAV_GROUP_LABELS.insights,
    icon: BarChart3,
    keywords: ['charts', 'metrics', 'study breakdown'],
    contextCapability: 'none',
    wideLayout: true,
  },
  {
    id: 'weekly-review',
    to: '/insights/review/weekly',
    label: 'Weekly Review',
    group: 'insights',
    groupLabel: NAV_GROUP_LABELS.insights,
    icon: CalendarCheck2,
    keywords: ['reflection', 'weekly'],
    contextCapability: 'none',
    wideLayout: true,
  },
  {
    id: 'monthly-review',
    to: '/insights/review/monthly',
    label: 'Monthly Review',
    group: 'insights',
    groupLabel: NAV_GROUP_LABELS.insights,
    icon: CalendarCheck2,
    keywords: ['reflection', 'monthly'],
    contextCapability: 'none',
    wideLayout: true,
  },

  // System
  {
    id: 'settings',
    to: '/system/settings',
    label: 'Settings',
    group: 'system',
    groupLabel: NAV_GROUP_LABELS.system,
    icon: Settings,
    matchPrefixes: ['/system/settings'],
    keywords: ['appearance', 'theme', 'preferences', 'shortcuts', 'security', 'mode'],
    contextCapability: 'none',
    wideLayout: true,
  },
  {
    id: 'storage',
    to: '/system/storage',
    label: 'Storage & Backup',
    group: 'system',
    groupLabel: NAV_GROUP_LABELS.system,
    icon: HardDrive,
    matchPrefixes: ['/system/storage', '/system/import-export', '/system/backup'],
    keywords: ['export', 'backup', 'files', 'storage'],
    contextCapability: 'none',
    wideLayout: true,
  },
  {
    id: 'trash',
    to: '/system/trash',
    label: 'Trash',
    group: 'system',
    groupLabel: NAV_GROUP_LABELS.system,
    icon: Trash2,
    keywords: ['deleted', 'restore'],
    contextCapability: 'none',
    wideLayout: true,
  },
];

export const ROUTE_GROUPS = NAV_GROUP_ORDER.map((id) => ({
  id,
  label: NAV_GROUP_LABELS[id],
  items: ROUTE_REGISTRY.filter((entry) => entry.group === id),
}));

export function matchRouteConfig(pathname: string): RouteModuleConfig | undefined {
  if (pathname === '/') {
    return ROUTE_REGISTRY.find((r) => r.id === 'home');
  }
  return ROUTE_REGISTRY.find((entry) => {
    if (entry.to === '/') return false;
    if (pathname === entry.to) return true;
    return entry.matchPrefixes?.some((prefix) => pathname.startsWith(prefix)) ?? false;
  });
}

export interface BreadcrumbCrumb {
  label: string;
  to?: string;
}

/**
 * Resolves human-readable breadcrumbs from the centralized route registry and
 * active workspace entity names instead of displaying raw UUID segments.
 */
export function buildBreadcrumbs(
  pathname: string,
  snapshot?: WorkspaceSnapshot | null,
): BreadcrumbCrumb[] {
  if (pathname === '/') {
    return [{ label: 'Home' }];
  }

  const matched = matchRouteConfig(pathname);
  if (matched) {
    const crumbs: BreadcrumbCrumb[] = [];
    if (matched.group !== 'workspace') {
      crumbs.push({ label: matched.groupLabel });
    }
    crumbs.push({ label: matched.label, to: matched.to });

    if (pathname.startsWith('/knowledge/notes/')) {
      const noteId = pathname.slice('/knowledge/notes/'.length).split('/')[0];
      const note = snapshot?.notes.find((n) => n.id === noteId);
      crumbs.push({ label: note?.title || 'Document' });
    } else if (pathname.startsWith('/knowledge/vault/')) {
      const resId = pathname.slice('/knowledge/vault/'.length).split('/')[0];
      const resource = snapshot?.resources.find((r) => r.id === resId);
      crumbs.push({ label: resource?.title || 'Resource' });
    } else if (pathname.startsWith('/execution/projects/')) {
      const projId = pathname.slice('/execution/projects/'.length).split('/')[0];
      const project = snapshot?.projects.find((p) => p.id === projId);
      crumbs.push({ label: project?.name || 'Project' });
    }
    return crumbs;
  }

  return pathname
    .split('/')
    .filter(Boolean)
    .map((segment) => ({
      label: segment.replace(/-/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase()),
    }));
}
