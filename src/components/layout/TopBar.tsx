import { Fragment } from 'react';
import { Link, useLocation } from 'react-router-dom';
import {
  Check,
  Menu,
  Moon,
  PanelLeft,
  PanelRight,
  Plus,
  Search,
  Sun,
} from 'lucide-react';
import { useUpdatePreferences, useWorkspacePreferences } from '@/hooks/useWorkspaceData';
import { useUIStore } from '@/stores/useUIStore';
import { Button } from '@/components/ui/Button';

const ROUTE_LABEL_MAP: Record<string, string> = {
  '': 'Home',
  inbox: 'Inbox',
  today: 'Today',
  favorites: 'Favorites',
  activity: 'Recent Activity',
  knowledge: 'Knowledge',
  vault: 'Knowledge Vault',
  notes: 'Notes',
  library: 'Digital Library',
  graph: 'Knowledge Graph',
  databases: 'Custom Databases',
  execution: 'Execution',
  tasks: 'Tasks',
  projects: 'Projects',
  calendar: 'Calendar',
  focus: 'Focus Sessions',
  learning: 'Learning OS',
  revision: 'Revision Centre',
  skills: 'Skills',
  goals: 'Goals & Roadmaps',
  insights: 'Insights',
  analytics: 'Analytics',
  review: 'Review',
  weekly: 'Weekly',
  monthly: 'Monthly',
  system: 'System',
  settings: 'Settings',
  storage: 'Storage & Backup',
  trash: 'Trash',
};

export function TopBar() {
  const location = useLocation();
  const { data: prefs } = useWorkspacePreferences();
  const updatePrefs = useUpdatePreferences();

  const setCommandPaletteOpen = useUIStore((s) => s.setCommandPaletteOpen);
  const setQuickCaptureOpen = useUIStore((s) => s.setQuickCaptureOpen);
  const setMobileDrawerOpen = useUIStore((s) => s.setMobileDrawerOpen);
  const inspectorOpen = useUIStore((s) => s.inspectorOpen);
  const setInspectorOpen = useUIStore((s) => s.setInspectorOpen);
  const saveIndicator = useUIStore((s) => s.saveIndicator);

  const segments = location.pathname.split('/').filter(Boolean);
  const breadcrumbs =
    segments.length === 0
      ? [{ label: 'Home', to: '/' }]
      : [
          { label: 'Home', to: '/' },
          ...segments.map((seg, i) => ({
            label: ROUTE_LABEL_MAP[seg] ?? (seg.length > 18 ? `${seg.slice(0, 14)}…` : seg),
            to: '/' + segments.slice(0, i + 1).join('/'),
          })),
        ];

  const isDark =
    prefs?.theme === 'dark' ||
    (prefs?.theme === 'system' &&
      typeof window !== 'undefined' &&
      window.matchMedia?.('(prefers-color-scheme: dark)').matches);

  const toggleTheme = () => {
    updatePrefs.mutate({ theme: isDark ? 'light' : 'dark' });
  };

  return (
    <header className="flex h-12 items-center justify-between gap-2 border-b border-[var(--border-primary)] bg-[var(--bg-surface)] px-3 sm:px-4 shrink-0 no-print">
      <div className="flex items-center gap-2 min-w-0">
        <button
          type="button"
          aria-label="Open navigation menu"
          onClick={() => setMobileDrawerOpen(true)}
          className="md:hidden rounded-[6px] p-1.5 text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
        >
          <Menu className="w-4 h-4" />
        </button>

        <button
          type="button"
          aria-label={prefs?.sidebarCollapsed ? 'Show sidebar' : 'Hide sidebar'}
          title="Toggle sidebar (Ctrl+B)"
          onClick={() =>
            updatePrefs.mutate({ sidebarCollapsed: !prefs?.sidebarCollapsed })
          }
          className="hidden md:inline-flex rounded-[6px] p-1.5 text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
        >
          <PanelLeft className="w-4 h-4" />
        </button>

        <nav aria-label="Breadcrumb" className="flex items-center gap-1 text-[12.5px] min-w-0 overflow-hidden">
          {breadcrumbs.map((crumb, idx) => (
            <Fragment key={crumb.to}>
              {idx > 0 && <span className="text-[var(--text-muted)]">/</span>}
              {idx === breadcrumbs.length - 1 ? (
                <span className="font-medium text-[var(--text-primary)] truncate">
                  {crumb.label}
                </span>
              ) : (
                <Link
                  to={crumb.to}
                  className="text-[var(--text-secondary)] hover:text-[var(--text-primary)] truncate hidden sm:inline"
                >
                  {crumb.label}
                </Link>
              )}
            </Fragment>
          ))}
        </nav>
      </div>

      <div className="flex items-center gap-1.5 sm:gap-2 shrink-0">
        <span
          aria-live="polite"
          className="hidden lg:inline-flex items-center gap-1 rounded-[5px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-2 py-0.5 text-[11px] font-mono text-[var(--text-muted)]"
        >
          {saveIndicator === 'saving' ? (
            'Saving local…'
          ) : saveIndicator === 'error' ? (
            <span className="text-[var(--status-error)]">Save error</span>
          ) : (
            <>
              <Check className="w-3 h-3 text-[var(--status-success)]" aria-hidden="true" />
              Local IndexedDB
            </>
          )}
        </span>

        <button
          type="button"
          onClick={() => setCommandPaletteOpen(true)}
          aria-label="Open global search and command palette"
          className="inline-flex h-8 items-center gap-2 rounded-[6px] border border-[var(--border-primary)] bg-[var(--bg-app)] px-2.5 text-xs text-[var(--text-secondary)] hover:border-[var(--border-strong)] hover:text-[var(--text-primary)] cursor-pointer"
        >
          <Search className="w-3.5 h-3.5" aria-hidden="true" />
          <span className="hidden sm:inline">Search…</span>
          <kbd className="hidden md:inline rounded bg-[var(--bg-elevated)] px-1 py-0.2 font-mono text-[10px] text-[var(--text-muted)]">
            Ctrl K
          </kbd>
        </button>

        <Button
          variant="primary"
          size="sm"
          icon={<Plus className="w-3.5 h-3.5" />}
          onClick={() => setQuickCaptureOpen(true)}
        >
          <span className="hidden sm:inline">Quick Capture</span>
          <span className="sm:hidden">Capture</span>
        </Button>

        <button
          type="button"
          aria-label={isDark ? 'Switch to Light theme' : 'Switch to Midnight Dark theme'}
          title={isDark ? 'Switch to Light theme' : 'Switch to Midnight Dark theme'}
          onClick={toggleTheme}
          className="rounded-[6px] p-1.5 text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
        >
          {isDark ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
        </button>

        <button
          type="button"
          aria-label={inspectorOpen ? 'Close contextual inspector' : 'Open contextual inspector'}
          title="Toggle inspector (Ctrl+I)"
          onClick={() => setInspectorOpen(!inspectorOpen)}
          className={`rounded-[6px] p-1.5 cursor-pointer transition-colors ${
            inspectorOpen
              ? 'bg-[var(--accent-soft)] text-[var(--accent-primary)]'
              : 'text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]'
          }`}
        >
          <PanelRight className="w-4 h-4" />
        </button>
      </div>
    </header>
  );
}
