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
import { motion } from 'motion/react';
import { SiriusCelestialMark } from '@/components/shared/SiriusCelestialMark';
import { CompactNavigationGroup } from '@/components/ui/WorkspacePrimitives';
import {
  useUpdatePreferences,
  useWorkspacePreferences,
  useWorkspaceSnapshot,
} from '@/hooks/useWorkspaceData';
import { useAuthStore } from '@/stores/useAuthStore';
import { useUIStore } from '@/stores/useUIStore';
import { MOTION_SPRINGS } from '@/styles/motion';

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

  const [dragWidth, setDragWidth] = useState<number | null>(null);

  const compact = !mobile && Boolean(prefs?.sidebarCompact);
  const widthPx = mobile ? 248 : compact ? 56 : (dragWidth ?? prefs?.sidebarWidth ?? 236);
  const collapsedGroups = prefs?.collapsedSidebarGroups ?? {};

  const counts = snapshot as {overviewInboxCount?:number;overviewTrashCount?:number} | undefined;
  const inboxCount = counts?.overviewInboxCount ??
    snapshot?.inbox.filter((i) => !i.deletedAt && i.status === 'unprocessed').length ?? 0;
  const trashCount = counts?.overviewTrashCount ??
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
        { label: 'Home', to: '/', icon: <Home className="w-[15px] h-[15px]" /> },
        { label: 'Inbox', to: '/inbox', icon: <Inbox className="w-[15px] h-[15px]" />, badge: inboxCount },
        { label: 'Today', to: '/today', icon: <Sun className="w-[15px] h-[15px]" /> },
        { label: 'Favorites', to: '/favorites', icon: <Star className="w-[15px] h-[15px]" /> },
        { label: 'Recent Activity', to: '/activity', icon: <Activity className="w-[15px] h-[15px]" /> },
      ],
    },
    {
      id: 'knowledge',
      label: 'Knowledge',
      items: [
        { label: 'Knowledge Vault', to: '/knowledge/vault', icon: <Bookmark className="w-[15px] h-[15px]" /> },
        { label: 'Notes', to: '/knowledge/notes', icon: <FileText className="w-[15px] h-[15px]" /> },
        { label: 'Digital Library', to: '/knowledge/library', icon: <Library className="w-[15px] h-[15px]" /> },
        { label: 'Knowledge Graph', to: '/knowledge/graph', icon: <Network className="w-[15px] h-[15px]" /> },
        { label: 'Custom Databases', to: '/knowledge/databases', icon: <Table2 className="w-[15px] h-[15px]" /> },
      ],
    },
    {
      id: 'execution',
      label: 'Execution',
      items: [
        { label: 'Tasks', to: '/execution/tasks', icon: <CheckSquare className="w-[15px] h-[15px]" /> },
        { label: 'Projects', to: '/execution/projects', icon: <FolderKanban className="w-[15px] h-[15px]" /> },
        { label: 'Calendar', to: '/execution/calendar', icon: <Calendar className="w-[15px] h-[15px]" /> },
        { label: 'Focus Sessions', to: '/execution/focus', icon: <Clock className="w-[15px] h-[15px]" /> },
      ],
    },
    {
      id: 'learning',
      label: 'Learning & Growth',
      items: [
        { label: 'Learning OS', to: '/learning', icon: <GraduationCap className="w-[15px] h-[15px]" /> },
        { label: 'Revision Centre', to: '/learning/revision', icon: <RefreshCw className="w-[15px] h-[15px]" /> },
        { label: 'Skills', to: '/learning/skills', icon: <Award className="w-[15px] h-[15px]" /> },
        { label: 'Goals & Roadmaps', to: '/learning/goals', icon: <Target className="w-[15px] h-[15px]" /> },
      ],
    },
    {
      id: 'insights',
      label: 'Insights',
      items: [
        { label: 'Analytics', to: '/insights/analytics', icon: <BarChart3 className="w-[15px] h-[15px]" /> },
        { label: 'Weekly Review', to: '/insights/review/weekly', icon: <Compass className="w-[15px] h-[15px]" /> },
        { label: 'Monthly Review', to: '/insights/review/monthly', icon: <BookOpen className="w-[15px] h-[15px]" /> },
      ],
    },
    {
      id: 'system',
      label: 'System',
      items: [
        { label: 'Settings', to: '/system/settings', icon: <Settings className="w-[15px] h-[15px]" /> },
        { label: 'Storage & Backup', to: '/system/storage', icon: <HardDrive className="w-[15px] h-[15px]" /> },
        { label: 'Trash', to: '/system/trash', icon: <Trash2 className="w-[15px] h-[15px]" />, badge: trashCount },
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
    updatePrefs.mutate({
      collapsedSidebarGroups: {
        ...collapsedGroups,
        [id]: !collapsedGroups[id],
      },
    });
  };

  const handleLinkClick = () => {
    if (mobile) setMobileDrawerOpen(false);
  };

  const startResize = (e: React.MouseEvent) => {
    if (compact || mobile) return;
    e.preventDefault();
    const startX = e.clientX;
    const initialW = widthPx;
    let latestW = initialW;

    const onMove = (ev: MouseEvent) => {
      latestW = Math.max(200, Math.min(320, initialW + (ev.clientX - startX)));
      setDragWidth(latestW);
    };
    const onUp = () => {
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('mouseup', onUp);
      setDragWidth(null);
      updatePrefs.mutate({ sidebarWidth: latestW });
    };
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onUp);
  };

  return (
    <aside
      aria-label="Primary navigation"
      style={{ width: `${widthPx}px` }}
      className={`relative flex h-full flex-col border-r border-[var(--border-subtle)] bg-[var(--bg-surface)] select-none ${
        dragWidth === null
          ? 'transition-[width] duration-[var(--motion-duration-panel)] ease-[var(--motion-ease-out)]'
          : ''
      }`}
    >
      {/* Clean brand header */}
      <div className="flex h-11 items-center justify-between px-3 shrink-0">
        <Link
          to="/"
          onClick={handleLinkClick}
          className="flex items-center gap-2 min-w-0"
          title="SiriusOS Home"
        >
          <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-[5px]">
            <SiriusCelestialMark size={17} ambientRing />
          </span>
          {!compact && (
            <span className="text-[14px] font-semibold tracking-tight text-[var(--text-primary)] truncate">
              SiriusOS
            </span>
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

      {/* Scrollable navigation */}
      <nav className="flex-1 overflow-y-auto px-2 py-2 space-y-3">
        {navGroups.map((group) => (
          <CompactNavigationGroup
            key={group.id}
            label={group.label}
            collapsed={Boolean(collapsedGroups[group.id])}
            compact={compact}
            onToggle={() => toggleGroup(group.id)}
          >
            <ul className="space-y-0.5">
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
                      className={`relative flex items-center justify-between gap-2 rounded-[6px] px-2 py-1 text-[13px] transition-colors duration-150 ${
                        active
                          ? 'text-[var(--text-primary)] font-medium'
                          : 'text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]'
                      } ${compact ? 'justify-center px-0 py-1.5' : ''}`}
                    >
                      {active && (
                        <motion.span
                          layoutId={mobile ? 'sirius-nav-indicator-mobile' : 'sirius-nav-indicator'}
                          transition={MOTION_SPRINGS.navIndicator}
                          aria-hidden="true"
                          className="pointer-events-none absolute inset-0 rounded-[6px] bg-[var(--bg-active)]"
                        >
                          {!compact && (
                            <span className="absolute left-0 top-1.5 bottom-1.5 w-[2px] rounded-full bg-[var(--accent-primary)]" />
                          )}
                        </motion.span>
                      )}
                      <span className="relative z-10 flex items-center gap-2.5 min-w-0">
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
                        <span className="relative z-10 font-mono text-[11px] text-[var(--text-muted)] tabular-nums">
                          {item.badge}
                        </span>
                      )}
                    </NavLink>
                  </li>
                );
              })}
            </ul>
          </CompactNavigationGroup>
        ))}

        {/* Pinned & Favorite shortcuts */}
        {!compact && (pinnedNotes.length > 0 || favoriteCollections.length > 0) && (
          <div className="pt-2 border-t border-[var(--border-subtle)] space-y-2.5">
            {pinnedNotes.length > 0 && (
              <div>
                <div className="px-2 py-1 text-[11px] font-medium text-[var(--text-muted)]">
                  Pinned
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
                <div className="px-2 py-1 text-[11px] font-medium text-[var(--text-muted)]">
                  Collections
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
            <div className="px-2 py-1 text-[11px] font-medium text-[var(--text-muted)]">
              Recent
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

      {/* Footer lock action */}
      <div className="p-2 shrink-0">
        <button
          type="button"
          title="Lock Workspace"
          onClick={async () => {
            await logout();
            navigate('/login', { replace: true });
          }}
          className={`flex w-full items-center gap-2 rounded-[6px] px-2 py-1.5 text-[12.5px] text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer transition-colors ${
            compact ? 'justify-center px-0' : ''
          }`}
        >
          <LogOut className="w-3.5 h-3.5 shrink-0" />
          {!compact && <span>Lock Workspace</span>}
        </button>
      </div>

      {/* Adjustable desktop sidebar width handle */}
      {!compact && !mobile && (
        <div
          role="separator"
          aria-orientation="vertical"
          aria-label="Resize sidebar"
          onMouseDown={startResize}
          className="hidden md:block absolute top-0 right-0 bottom-0 w-1 cursor-col-resize hover:bg-[var(--accent-border)] transition-colors"
        />
      )}
    </aside>
  );
}
