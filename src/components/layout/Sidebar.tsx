import { useState, type MouseEvent } from 'react';
import {
  ChevronLeft,
  ChevronRight,
  Folder,
  FileText,
  LogOut,
  X,
} from 'lucide-react';
import { motion } from 'motion/react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { ROUTE_GROUPS } from '@/app/routeRegistry';
import { SiriusCelestialMark } from '@/components/shared/SiriusCelestialMark';
import { Tooltip } from '@/components/ui/Primitives';
import { CompactNavigationGroup } from '@/components/ui/WorkspacePrimitives';
import {
  useUpdatePreferences,
  useWorkspacePreferences,
  useWorkspaceSnapshot,
} from '@/hooks/useWorkspaceData';
import { useAuthStore } from '@/stores/useAuthStore';
import { useUIStore } from '@/stores/useUIStore';
import { MOTION_SPRINGS } from '@/styles/motion';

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
  const widthPx = mobile ? 256 : compact ? 64 : (dragWidth ?? prefs?.sidebarWidth ?? 240);
  const collapsedGroups = prefs?.collapsedSidebarGroups ?? {};

  const counts = snapshot as
    | { overviewInboxCount?: number; overviewTrashCount?: number }
    | undefined;
  const inboxCount =
    counts?.overviewInboxCount ??
    snapshot?.inbox.filter((i) => !i.deletedAt && i.status === 'unprocessed').length ??
    0;
  const trashCount =
    counts?.overviewTrashCount ??
    (snapshot?.resources.filter((x) => x.deletedAt).length ?? 0) +
      (snapshot?.notes.filter((x) => x.deletedAt).length ?? 0) +
      (snapshot?.tasks.filter((x) => x.deletedAt).length ?? 0) +
      (snapshot?.projects.filter((x) => x.deletedAt).length ?? 0) +
      (snapshot?.attachments.filter((x) => x.deletedAt).length ?? 0) +
      (snapshot?.collections.filter((x) => x.deletedAt).length ?? 0);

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

  const startResizing = (e: MouseEvent) => {
    if (compact || mobile) return;
    e.preventDefault();
    const startX = e.clientX;
    const initial = prefs?.sidebarWidth ?? 240;
    let latestW = initial;
    const onMove = (ev: globalThis.MouseEvent) => {
      latestW = Math.min(320, Math.max(204, initial + (ev.clientX - startX)));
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
      className={
        mobile
          ? 'relative flex h-full shrink-0 flex-col bg-[var(--bg-elevated)] border-r border-[var(--border-subtle)] select-none'
          : 'relative flex h-[calc(100vh-16px)] m-2 mr-0 shrink-0 flex-col rounded-[var(--radius-lg)] celestial-surface-panel select-none transition-[width] duration-150 overflow-hidden'
      }
    >
      {/* Celestial Dock Identity Header */}
      <div
        className={`flex items-center border-b border-[var(--border-subtle)]/80 shrink-0 h-[52px] ${
          compact ? 'justify-center px-2' : 'justify-between px-3.5'
        }`}
      >
        <Link
          to="/"
          onClick={handleLinkClick}
          className="flex items-center gap-2.5 min-w-0 group"
          title="SiriusOS — Celestial Home"
        >
          <SiriusCelestialMark size={20} ambientRing />
          {!compact && (
            <div className="min-w-0">
              <div className="text-[13.5px] font-semibold tracking-tight text-[var(--text-primary)] leading-none">
                SiriusOS
              </div>
              <div className="text-[9.5px] font-mono uppercase tracking-[0.14em] text-[var(--accent-starlight)]/85 mt-0.5 leading-none">
                Celestial
              </div>
            </div>
          )}
        </Link>

        {mobile ? (
          <button
            type="button"
            aria-label="Close navigation menu"
            onClick={() => setMobileDrawerOpen(false)}
            className="rounded-[var(--radius-xs)] p-1.5 text-[var(--text-muted)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-hover)] cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        ) : (
          !compact && (
            <Tooltip content="Compact icon dock">
              <button
                type="button"
                aria-label="Switch to compact icon sidebar"
                title="Compact icon mode"
                onClick={() => updatePrefs.mutate({ sidebarCompact: true })}
                className="rounded-[var(--radius-xs)] p-1 text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
              >
                <ChevronLeft className="w-3.5 h-3.5" />
              </button>
            </Tooltip>
          )
        )}
      </div>

      {compact && !mobile && (
        <div className="flex justify-center py-1.5 border-b border-[var(--border-subtle)]/60">
          <Tooltip content="Expand navigation dock">
            <button
              type="button"
              aria-label="Expand sidebar labels"
              title="Expand sidebar labels"
              onClick={() => updatePrefs.mutate({ sidebarCompact: false })}
              className="rounded-[var(--radius-xs)] p-1.5 text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
            >
              <ChevronRight className="w-3.5 h-3.5" />
            </button>
          </Tooltip>
        </div>
      )}

      {/* Navigation Modules from Centralized Route Registry */}
      <nav className="flex-1 overflow-y-auto px-2 py-2.5 space-y-3">
        {ROUTE_GROUPS.map((group) => (
          <CompactNavigationGroup
            key={group.id}
            label={group.label}
            collapsed={Boolean(collapsedGroups[group.id])}
            compact={compact}
            onToggle={() => toggleGroup(group.id)}
          >
            <ul className="space-y-0.5">
              {group.items.map((item) => {
                const isHome = item.to === '/';
                const active = isHome
                  ? location.pathname === '/'
                  : location.pathname === item.to ||
                    Boolean(
                      item.matchPrefixes?.some((prefix) =>
                        location.pathname.startsWith(prefix),
                      ),
                    );
                const Icon = item.icon;
                const badgeCount =
                  item.id === 'inbox' && inboxCount > 0
                    ? inboxCount
                    : item.id === 'trash' && trashCount > 0
                      ? trashCount
                      : undefined;

                const linkEl = (
                  <Link
                    to={item.to}
                    onClick={handleLinkClick}
                    aria-current={active ? 'page' : undefined}
                    className={`relative group flex items-center rounded-[var(--radius-xs)] transition-colors duration-150 ${
                      compact ? 'justify-center px-2 py-2' : 'justify-between px-2.5 py-1.5'
                    } ${
                      active
                        ? 'text-[var(--text-primary)] font-medium'
                        : 'text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]'
                    }`}
                  >
                    {active && (
                      <motion.span
                        layoutId={mobile ? 'dock-active-mobile' : 'dock-active-desktop'}
                        transition={MOTION_SPRINGS.navIndicator}
                        className="absolute inset-0 rounded-[var(--radius-xs)] bg-[var(--bg-active)] border border-[var(--accent-border)]/70"
                        aria-hidden="true"
                      />
                    )}
                    <span className="relative z-10 flex items-center gap-2.5 min-w-0">
                      <Icon
                        className={`w-4 h-4 shrink-0 transition-colors ${
                          active
                            ? 'text-[var(--accent-starlight)]'
                            : 'text-[var(--text-muted)] group-hover:text-[var(--text-secondary)]'
                        }`}
                      />
                      {!compact && <span className="truncate text-[13px]">{item.label}</span>}
                    </span>
                    {!compact && badgeCount !== undefined && (
                      <span
                        className={`relative z-10 ml-1 rounded-full px-1.5 py-0.5 font-mono text-[10px] font-medium tabular-nums ${
                          item.id === 'inbox'
                            ? 'bg-[var(--accent-soft)] text-[var(--accent-starlight)]'
                            : 'bg-[var(--bg-subtle)] text-[var(--text-muted)]'
                        }`}
                      >
                        {badgeCount}
                      </span>
                    )}
                  </Link>
                );

                return (
                  <li key={item.id}>
                    {compact ? <Tooltip content={item.label}>{linkEl}</Tooltip> : linkEl}
                  </li>
                );
              })}
            </ul>
          </CompactNavigationGroup>
        ))}

        {/* Quick Pinned / Collections / Recent Section */}
        {!compact &&
          (pinnedNotes.length > 0 || favoriteCollections.length > 0 || recentOpened.length > 0) && (
            <div className="pt-2.5 border-t border-[var(--border-subtle)]/80 space-y-2.5">
              {pinnedNotes.length > 0 && (
                <div>
                  <div className="px-2.5 py-1 text-[10px] font-semibold uppercase tracking-[0.08em] text-[var(--text-muted)]">
                    Pinned Notes
                  </div>
                  <ul className="space-y-0.5">
                    {pinnedNotes.slice(0, 4).map((note) => (
                      <li key={note.id}>
                        <Link
                          to={`/knowledge/notes/${note.id}`}
                          onClick={handleLinkClick}
                          className="flex items-center gap-2 rounded-[var(--radius-xs)] px-2.5 py-1 text-xs text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]"
                        >
                          <FileText className="w-3.5 h-3.5 shrink-0 text-[var(--accent-starlight)]" />
                          <span className="truncate">{note.title || 'Untitled note'}</span>
                        </Link>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {favoriteCollections.length > 0 && (
                <div>
                  <div className="px-2.5 py-1 text-[10px] font-semibold uppercase tracking-[0.08em] text-[var(--text-muted)]">
                    Collections
                  </div>
                  <ul className="space-y-0.5">
                    {favoriteCollections.slice(0, 4).map((col) => (
                      <li key={col.id}>
                        <Link
                          to={`/knowledge/vault?collection=${encodeURIComponent(col.id)}`}
                          onClick={handleLinkClick}
                          className="flex items-center gap-2 rounded-[var(--radius-xs)] px-2.5 py-1 text-xs text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]"
                        >
                          <Folder className="w-3.5 h-3.5 shrink-0 text-[var(--accent-cyan)]" />
                          <span className="truncate">{col.name}</span>
                        </Link>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {recentOpened.length > 0 && (
                <div>
                  <div className="px-2.5 py-1 text-[10px] font-semibold uppercase tracking-[0.08em] text-[var(--text-muted)]">
                    Recent
                  </div>
                  <ul className="space-y-0.5">
                    {recentOpened.slice(0, 4).map((item) => (
                      <li key={`${item.type}:${item.id}`}>
                        <Link
                          to={item.route}
                          onClick={handleLinkClick}
                          className="flex items-center gap-2 rounded-[var(--radius-xs)] px-2.5 py-1 text-xs text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]"
                        >
                          <span className="h-1.5 w-1.5 rounded-full bg-[var(--accent-violet)] shrink-0" />
                          <span className="truncate">{item.title}</span>
                        </Link>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}
      </nav>

      {/* Security Lock Footer */}
      <div className="p-2 border-t border-[var(--border-subtle)]/80 shrink-0">
        <button
          type="button"
          title="Lock Workspace"
          aria-label="Lock Workspace"
          onClick={async () => {
            await logout();
            navigate('/login', { replace: true });
          }}
          className={`flex w-full items-center gap-2 rounded-[var(--radius-xs)] px-2.5 py-2 text-xs font-medium text-[var(--text-secondary)] hover:bg-[var(--status-error-soft)] hover:text-[var(--status-error)] transition-colors cursor-pointer ${
            compact ? 'justify-center' : ''
          }`}
        >
          <LogOut className="w-3.5 h-3.5 shrink-0" />
          {!compact && <span>Lock Workspace</span>}
        </button>
      </div>

      {/* Drag resize edge */}
      {!compact && !mobile && (
        <div
          role="separator"
          aria-orientation="vertical"
          aria-label="Resize sidebar"
          onMouseDown={startResizing}
          className="absolute right-0 top-0 bottom-0 w-1 cursor-col-resize hover:bg-[var(--accent-vibrant)]/50 transition-colors"
        />
      )}
    </aside>
  );
}
