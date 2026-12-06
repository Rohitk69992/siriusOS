import type { ReactNode } from 'react';
import { useState } from 'react';
import { NavLink, Link, useLocation, useNavigate } from 'react-router-dom';
import {
  Activity,
  Award,
  BarChart3,
  BookOpen,
  Bookmark,
  Calendar,
  CheckSquare,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Clock,
  Compass,
  Database,
  FileText,
  FolderKanban,
  FolderOpen,
  GraduationCap,
  HardDrive,
  Home,
  Inbox,
  Library,
  LogOut,
  Network,
  Pin,
  RefreshCw,
  Settings,
  Star,
  Sun,
  Table2,
  Target,
  Trash2,
  X,
} from 'lucide-react';
import { useUpdatePreferences, useWorkspacePreferences, useWorkspaceSnapshot } from '@/hooks/useWorkspaceData';
import { useAuthStore } from '@/stores/useAuthStore';
import { useUIStore } from '@/stores/useUIStore';

interface NavItem {
  label: string;
  to: string;
  icon: ReactNode;
  badge?: number;
}

interface NavGroup {
  id: string;
  label: string;
  items: NavItem[];
}

export function Sidebar({ mobile = false }: { mobile?: boolean }) {
  const location = useLocation();
  const navigate = useNavigate();
  const { data: snapshot } = useWorkspaceSnapshot();
  const { data: prefs } = useWorkspacePreferences();
  const updatePrefs = useUpdatePreferences();
  const logout = useAuthStore((s) => s.logout);
  const recentOpened = useUIStore((s) => s.recentOpened);
  const setMobileDrawerOpen = useUIStore((s) => s.setMobileDrawerOpen);

  const [collapsedGroups, setCollapsedGroups] = useState<Record<string, boolean>>({});

  const compact = !mobile && Boolean(prefs?.sidebarCompact);
  const inboxCount = snapshot?.inbox.filter((i) => !i.deletedAt && i.status === 'unprocessed').length ?? 0;
  const trashCount =
    (snapshot?.resources.filter((x) => x.deletedAt).length ?? 0) +
    (snapshot?.notes.filter((x) => x.deletedAt).length ?? 0) +
    (snapshot?.tasks.filter((x) => x.deletedAt).length ?? 0) +
    (snapshot?.projects.filter((x) => x.deletedAt).length ?? 0) +
    (snapshot?.attachments.filter((x) => x.deletedAt).length ?? 0) +
    (snapshot?.collections.filter((x) => x.deletedAt).length ?? 0);

  const navGroups: NavGroup[] = [
    {
      id: 'workspace',
      label: 'Workspace',
      items: [
        { label: 'Home', to: '/', icon: <Home className="w-4 h-4" /> },
        { label: 'Inbox', to: '/inbox', icon: <Inbox className="w-4 h-4" />, badge: inboxCount },
        { label: 'Today', to: '/today', icon: <Sun className="w-4 h-4" /> },
        { label: 'Favorites', to: '/favorites', icon: <Star className="w-4 h-4" /> },
        { label: 'Recent Activity', to: '/activity', icon: <Activity className="w-4 h-4" /> },
      ],
    },
    {
      id: 'knowledge',
      label: 'Knowledge',
      items: [
        { label: 'Knowledge Vault', to: '/knowledge/vault', icon: <Bookmark className="w-4 h-4" /> },
        { label: 'Notes', to: '/knowledge/notes', icon: <FileText className="w-4 h-4" /> },
        { label: 'Digital Library', to: '/knowledge/library', icon: <Library className="w-4 h-4" /> },
        { label: 'Knowledge Graph', to: '/knowledge/graph', icon: <Network className="w-4 h-4" /> },
        { label: 'Custom Databases', to: '/knowledge/databases', icon: <Table2 className="w-4 h-4" /> },
      ],
    },
    {
      id: 'execution',
      label: 'Execution',
      items: [
        { label: 'Tasks', to: '/execution/tasks', icon: <CheckSquare className="w-4 h-4" /> },
        { label: 'Projects', to: '/execution/projects', icon: <FolderKanban className="w-4 h-4" /> },
        { label: 'Calendar', to: '/execution/calendar', icon: <Calendar className="w-4 h-4" /> },
        { label: 'Focus Sessions', to: '/execution/focus', icon: <Clock className="w-4 h-4" /> },
      ],
    },
    {
      id: 'learning',
      label: 'Learning & Growth',
      items: [
        { label: 'Learning OS', to: '/learning', icon: <GraduationCap className="w-4 h-4" /> },
        { label: 'Revision Centre', to: '/learning/revision', icon: <RefreshCw className="w-4 h-4" /> },
        { label: 'Skills', to: '/learning/skills', icon: <Award className="w-4 h-4" /> },
        { label: 'Goals & Roadmaps', to: '/learning/goals', icon: <Target className="w-4 h-4" /> },
      ],
    },
    {
      id: 'insights',
      label: 'Insights',
      items: [
        { label: 'Analytics', to: '/insights/analytics', icon: <BarChart3 className="w-4 h-4" /> },
        { label: 'Weekly Review', to: '/insights/review/weekly', icon: <Compass className="w-4 h-4" /> },
        { label: 'Monthly Review', to: '/insights/review/monthly', icon: <BookOpen className="w-4 h-4" /> },
      ],
    },
    {
      id: 'system',
      label: 'System',
      items: [
        { label: 'Settings', to: '/system/settings', icon: <Settings className="w-4 h-4" /> },
        { label: 'Storage & Backup', to: '/system/storage', icon: <HardDrive className="w-4 h-4" /> },
        { label: 'Trash', to: '/system/trash', icon: <Trash2 className="w-4 h-4" />, badge: trashCount },
      ],
    },
  ];

  const favoriteCollections = (snapshot?.collections ?? []).filter(
    (c) => !c.deletedAt && !c.archivedAt && c.favorite,
  );
  const pinnedNotes = (snapshot?.notes ?? []).filter(
    (n) => !n.deletedAt && !n.archivedAt && n.pinned,
  );

  const toggleGroup = (id: string) => {
    setCollapsedGroups((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const handleLinkClick = () => {
    if (mobile) setMobileDrawerOpen(false);
  };

  return (
    <aside
      aria-label="Primary navigation"
      className={`flex h-full flex-col border-r border-[var(--border-primary)] bg-[var(--bg-surface)] select-none ${
        compact ? 'w-[60px]' : 'w-[240px]'
      }`}
    >
      {/* Brand header */}
      <div className="flex h-12 items-center justify-between border-b border-[var(--border-subtle)] px-3 shrink-0">
        <Link
          to="/"
          onClick={handleLinkClick}
          className="flex items-center gap-2 min-w-0"
          title="SiriusOS Home"
        >
          <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-[6px] border border-[var(--border-primary)] bg-[var(--bg-app)]">
            <svg width="16" height="16" viewBox="0 0 32 32" fill="none" aria-hidden="true">
              <path
                d="M16 5L19 13L27 16L19 19L16 27L13 19L5 16L13 13L16 5Z"
                stroke="var(--accent-primary)"
                strokeWidth="2.2"
                strokeLinejoin="round"
              />
              <circle cx="16" cy="16" r="2.2" fill="var(--text-primary)" />
            </svg>
          </span>
          {!compact && (
            <div className="min-w-0">
              <div className="text-[13.5px] font-semibold tracking-tight text-[var(--text-primary)] truncate">
                SiriusOS
              </div>
              <div className="text-[10px] font-mono text-[var(--text-muted)] leading-none">
                PHASE 1 · LOCAL
              </div>
            </div>
          )}
        </Link>

        {mobile ? (
          <button
            type="button"
            aria-label="Close navigation menu"
            onClick={() => setMobileDrawerOpen(false)}
            className="rounded-[5px] p-1 text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        ) : (
          <button
            type="button"
            aria-label={compact ? 'Expand sidebar labels' : 'Switch to compact icon sidebar'}
            title={compact ? 'Expand sidebar labels' : 'Compact icon mode'}
            onClick={() => updatePrefs.mutate({ sidebarCompact: !compact })}
            className="rounded-[5px] p-1 text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
          >
            {compact ? <ChevronRight className="w-3.5 h-3.5" /> : <ChevronLeft className="w-3.5 h-3.5" />}
          </button>
        )}
      </div>

      {/* Scrollable nav groups */}
      <nav className="flex-1 overflow-y-auto px-2 py-2.5 space-y-3">
        {navGroups.map((group) => {
          const isCollapsed = Boolean(collapsedGroups[group.id]);
          return (
            <div key={group.id}>
              {!compact && (
                <button
                  type="button"
                  onClick={() => toggleGroup(group.id)}
                  className="flex w-full items-center justify-between px-2 py-1 text-[10.5px] font-semibold uppercase tracking-wider text-[var(--text-muted)] hover:text-[var(--text-secondary)] cursor-pointer"
                >
                  <span>{group.label}</span>
                  {isCollapsed ? (
                    <ChevronRight className="w-3 h-3" />
                  ) : (
                    <ChevronDown className="w-3 h-3" />
                  )}
                </button>
              )}

              {(!isCollapsed || compact) && (
                <ul className="mt-0.5 space-y-0.5">
                  {group.items.map((item) => {
                    const isExactHome = item.to === '/';
                    const active = isExactHome
                      ? location.pathname === '/'
                      : location.pathname === item.to ||
                        (item.to !== '/learning' && location.pathname.startsWith(item.to + '/'));

                    return (
                      <li key={item.to}>
                        <NavLink
                          to={item.to}
                          onClick={handleLinkClick}
                          title={compact ? item.label : undefined}
                          className={`flex items-center justify-between gap-2 rounded-[6px] px-2 py-1.5 text-[13px] transition-colors duration-150 ${
                            active
                              ? 'bg-[var(--accent-soft)] text-[var(--text-primary)] font-medium'
                              : 'text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]'
                          } ${compact ? 'justify-center px-0' : ''}`}
                        >
                          <span className="flex items-center gap-2.5 min-w-0">
                            <span
                              className={
                                active ? 'text-[var(--accent-primary)]' : 'text-[var(--text-muted)]'
                              }
                            >
                              {item.icon}
                            </span>
                            {!compact && <span className="truncate">{item.label}</span>}
                          </span>
                          {!compact && item.badge !== undefined && item.badge > 0 && (
                            <span className="rounded-[4px] bg-[var(--bg-elevated)] px-1.5 py-0.2 text-[10.5px] font-mono text-[var(--text-secondary)]">
                              {item.badge}
                            </span>
                          )}
                        </NavLink>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          );
        })}

        {/* Pinned pages & Favorite collections */}
        {!compact && (pinnedNotes.length > 0 || favoriteCollections.length > 0) && (
          <div className="pt-2 border-t border-[var(--border-subtle)] space-y-2">
            {pinnedNotes.length > 0 && (
              <div>
                <div className="px-2 py-1 text-[10.5px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                  Pinned Pages
                </div>
                <ul className="space-y-0.5">
                  {pinnedNotes.slice(0, 4).map((note) => (
                    <li key={note.id}>
                      <Link
                        to={`/knowledge/notes/${note.id}`}
                        onClick={handleLinkClick}
                        className="flex items-center gap-2 rounded-[6px] px-2 py-1 text-[12.5px] text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]"
                      >
                        <Pin className="w-3 h-3 text-[var(--accent-primary)] shrink-0" />
                        <span className="truncate">{note.title || 'Untitled note'}</span>
                      </Link>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {favoriteCollections.length > 0 && (
              <div>
                <div className="px-2 py-1 text-[10.5px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                  Favorite Collections
                </div>
                <ul className="space-y-0.5">
                  {favoriteCollections.slice(0, 4).map((col) => (
                    <li key={col.id}>
                      <Link
                        to={`/knowledge/vault?collection=${col.id}`}
                        onClick={handleLinkClick}
                        className="flex items-center gap-2 rounded-[6px] px-2 py-1 text-[12.5px] text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]"
                      >
                        <FolderOpen className="w-3.5 h-3.5 text-[var(--text-muted)] shrink-0" />
                        <span className="truncate">{col.name}</span>
                      </Link>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}

        {/* Recently opened items */}
        {!compact && recentOpened.length > 0 && (
          <div className="pt-2 border-t border-[var(--border-subtle)]">
            <div className="px-2 py-1 text-[10.5px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
              Recently Opened
            </div>
            <ul className="space-y-0.5">
              {recentOpened.slice(0, 4).map((item) => (
                <li key={`${item.type}:${item.id}`}>
                  <Link
                    to={item.route}
                    onClick={handleLinkClick}
                    className="flex items-center gap-2 rounded-[6px] px-2 py-1 text-[12px] text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]"
                  >
                    <Database className="w-3 h-3 shrink-0" />
                    <span className="truncate">{item.title}</span>
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        )}
      </nav>

      {/* Footer actions */}
      <div className="border-t border-[var(--border-subtle)] p-2 flex flex-col gap-1 shrink-0">
        <button
          type="button"
          title="Lock / Logout Preview"
          onClick={() => {
            logout();
            navigate('/login');
          }}
          className={`flex items-center gap-2 rounded-[6px] px-2 py-1.5 text-[12.5px] text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer ${
            compact ? 'justify-center px-0' : ''
          }`}
        >
          <LogOut className="w-3.5 h-3.5 shrink-0" />
          {!compact && <span>Lock Workspace</span>}
        </button>
      </div>
    </aside>
  );
}
