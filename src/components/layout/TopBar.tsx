import { Fragment } from 'react';
import { Link, useLocation } from 'react-router-dom';
import {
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
import { Tooltip } from '@/components/ui/Primitives';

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
    <header className="flex h-11 items-center justify-between gap-2 border-b border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 sm:px-5 shrink-0 no-print">
      <div className="flex items-center gap-2 min-w-0">
        <button
          type="button"
          aria-label="Open navigation menu"
          onClick={() => setMobileDrawerOpen(true)}
          className="md:hidden rounded-[5px] p-1 text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
        >
          <Menu className="w-4 h-4" />
        </button>

        <Tooltip content={prefs?.sidebarCollapsed ? 'Show sidebar (Ctrl+B)' : 'Hide sidebar (Ctrl+B)'}>
          <button
            type="button"
            aria-label={prefs?.sidebarCollapsed ? 'Show sidebar' : 'Hide sidebar'}
            onClick={() =>
              updatePrefs.mutate({ sidebarCollapsed: !prefs?.sidebarCollapsed })
            }
            className="hidden md:inline-flex rounded-[5px] p-1 text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
          >
            <PanelLeft className="w-4 h-4" />
          </button>
        </Tooltip>

        <nav aria-label="Breadcrumb" className="flex items-center gap-1.5 text-[12.5px] min-w-0 overflow-hidden">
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
                  className="text-[var(--text-muted)] hover:text-[var(--text-primary)] truncate hidden sm:inline"
                >
                  {crumb.label}
                </Link>
              )}
            </Fragment>
          ))}
        </nav>

        {(saveIndicator === 'saving' || saveIndicator === 'error') && (
          <span
            aria-live="polite"
            className={`text-[11px] font-mono ml-2 ${
              saveIndicator === 'error' ? 'text-[var(--status-error)]' : 'text-[var(--text-muted)]'
            }`}
          >
            {saveIndicator === 'saving' ? 'Saving…' : 'Save error'}
          </span>
        )}
      </div>

      <div className="flex items-center gap-1 sm:gap-1.5 shrink-0">
        <Tooltip content="Search and command palette (Ctrl+K)">
          <button
            type="button"
            onClick={() => setCommandPaletteOpen(true)}
            aria-label="Open global search and command palette"
            className="inline-flex h-7.5 items-center gap-2 rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 text-[12px] text-[var(--text-muted)] hover:border-[var(--border-primary)] hover:text-[var(--text-primary)] cursor-pointer transition-colors"
          >
            <Search className="w-3.5 h-3.5" aria-hidden="true" />
            <span className="hidden sm:inline">Search…</span>
            <kbd className="hidden md:inline font-mono text-[10px] opacity-75">Ctrl K</kbd>
          </button>
        </Tooltip>

        <Button
          variant="primary"
          size="xs"
          icon={<Plus className="w-3.5 h-3.5" />}
          onClick={() => setQuickCaptureOpen(true)}
        >
          <span className="hidden sm:inline">Quick Capture</span>
          <span className="sm:hidden">Capture</span>
        </Button>

        <Tooltip content={isDark ? 'Switch to Light theme' : 'Switch to Midnight Dark theme'}>
          <button
            type="button"
            aria-label={isDark ? 'Switch to Light theme' : 'Switch to Midnight Dark theme'}
            onClick={toggleTheme}
            className="rounded-[5px] p-1.5 text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
          >
            {isDark ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
          </button>
        </Tooltip>

        <Tooltip content="Toggle contextual inspector (Ctrl+I)">
          <button
            type="button"
            aria-label={inspectorOpen ? 'Close contextual inspector' : 'Open contextual inspector'}
            onClick={() => setInspectorOpen(!inspectorOpen)}
            className={`rounded-[5px] p-1.5 cursor-pointer transition-colors ${
              inspectorOpen
                ? 'bg-[var(--accent-soft)] text-[var(--accent-primary)]'
                : 'text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]'
            }`}
          >
            <PanelRight className="w-4 h-4" />
          </button>
        </Tooltip>
      </div>
    </header>
  );
}
