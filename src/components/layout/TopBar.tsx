import { Fragment, useEffect, useState } from 'react';
import {
  Eye,
  Menu,
  Moon,
  PanelRightClose,
  PanelRightOpen,
  Plus,
  Search,
  Sparkles,
  Sun,
  Timer,
} from 'lucide-react';
import { Link, useLocation } from 'react-router-dom';
import { buildBreadcrumbs } from '@/app/routeRegistry';
import { Button } from '@/components/ui/Button';
import { KbdPill } from '@/components/ui/SpatialSurface';
import { Tooltip } from '@/components/ui/Primitives';
import { useEffectiveMotion } from '@/hooks/useEffectiveMotion';
import {
  useUpdatePreferences,
  useWorkspacePreferences,
  useWorkspaceSnapshot,
} from '@/hooks/useWorkspaceData';
import { useFocusStore } from '@/stores/useFocusStore';
import { useUIStore } from '@/stores/useUIStore';
import type { CelestialVisualMode } from '@/types/presentation';

const VISUAL_MODE_LABELS: Record<CelestialVisualMode, string> = {
  focus: 'Focus',
  celestial: 'Celestial',
  immersive: 'Immersive',
};

const VISUAL_MODE_ORDER: CelestialVisualMode[] = ['focus', 'celestial', 'immersive'];

export function TopBar() {
  const location = useLocation();
  const { data: snapshot } = useWorkspaceSnapshot();
  const { data: prefs } = useWorkspacePreferences();
  const updatePrefs = useUpdatePreferences();
  const { visualMode } = useEffectiveMotion();

  const setCommandPaletteOpen = useUIStore((s) => s.setCommandPaletteOpen);
  const setQuickCaptureOpen = useUIStore((s) => s.setQuickCaptureOpen);
  const setMobileDrawerOpen = useUIStore((s) => s.setMobileDrawerOpen);
  const inspectorOpen = useUIStore((s) => s.inspectorOpen);
  const setInspectorOpen = useUIStore((s) => s.setInspectorOpen);
  const setVisualMode = useUIStore((s) => s.setVisualMode);
  const saveIndicator = useUIStore((s) => s.saveIndicator);

  const focusActive = useFocusStore((s) => s.active);
  const focusPaused = useFocusStore((s) => s.paused);
  const getRemainingSeconds = useFocusStore((s) => s.getRemainingSeconds);
  const [remainingSeconds, setRemainingSeconds] = useState(() => getRemainingSeconds());

  useEffect(() => {
    setRemainingSeconds(getRemainingSeconds());
    if (!focusActive || focusPaused) return;
    const timer = window.setInterval(() => {
      setRemainingSeconds(getRemainingSeconds());
    }, 1000);
    return () => window.clearInterval(timer);
  }, [focusActive, focusPaused, getRemainingSeconds]);

  const breadcrumbs = buildBreadcrumbs(location.pathname, snapshot);

  const isDark =
    prefs?.theme === 'dark' ||
    (prefs?.theme === 'system' &&
      typeof window !== 'undefined' &&
      window.matchMedia?.('(prefers-color-scheme: dark)').matches);

  const toggleTheme = () => {
    updatePrefs.mutate({ theme: isDark ? 'light' : 'dark' });
  };

  const cycleVisualMode = () => {
    const idx = VISUAL_MODE_ORDER.indexOf(visualMode);
    const next = VISUAL_MODE_ORDER[(idx + 1) % VISUAL_MODE_ORDER.length];
    setVisualMode(next);
  };

  const focusMinutes = String(Math.floor(remainingSeconds / 60)).padStart(2, '0');
  const focusSeconds = String(remainingSeconds % 60).padStart(2, '0');

  return (
    <header className="sticky top-0 z-20 flex h-[52px] shrink-0 items-center justify-between gap-3 border-b border-[var(--border-subtle)]/90 bg-[var(--bg-app)]/88 px-3 sm:px-5 backdrop-blur-md">
      {/* Left: Mobile drawer + Breadcrumb trail + Live status */}
      <div className="flex items-center gap-2.5 min-w-0 flex-1">
        <Tooltip content="Navigation dock">
          <button
            type="button"
            aria-label="Open navigation menu"
            onClick={() => setMobileDrawerOpen(true)}
            className="md:hidden inline-flex items-center justify-center rounded-[var(--radius-xs)] p-1.5 text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
          >
            <Menu className="w-4 h-4" />
          </button>
        </Tooltip>

        <nav aria-label="Breadcrumb" className="flex items-center gap-1.5 text-[12.5px] min-w-0 overflow-hidden">
          {breadcrumbs.map((crumb, idx) => (
            <Fragment key={`${crumb.label}-${idx}`}>
              {idx > 0 && <span className="text-[var(--text-muted)] select-none">/</span>}
              {idx === breadcrumbs.length - 1 || !crumb.to ? (
                <span
                  className={`truncate ${
                    idx === breadcrumbs.length - 1
                      ? 'font-medium text-[var(--text-primary)]'
                      : 'text-[var(--text-muted)]'
                  }`}
                >
                  {crumb.label}
                </span>
              ) : (
                <Link
                  to={crumb.to}
                  className="text-[var(--text-muted)] hover:text-[var(--text-primary)] transition-colors truncate"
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
            className={`ml-2 shrink-0 rounded-full px-2 py-0.5 font-mono text-[10.5px] ${
              saveIndicator === 'error'
                ? 'bg-[var(--status-error-soft)] text-[var(--status-error)]'
                : 'bg-[var(--bg-elevated)] text-[var(--text-muted)]'
            }`}
          >
            {saveIndicator === 'saving' ? 'Saving…' : 'Save error'}
          </span>
        )}
      </div>

      {/* Right: Search Palette + Focus Live Badge + Visual Mode + Quick Capture + Theme + Context Rail */}
      <div className="flex items-center gap-1.5 sm:gap-2 shrink-0">
        {focusActive && (
          <Link
            to="/execution/focus"
            aria-label="Active focus session"
            className="hidden sm:inline-flex items-center gap-1.5 rounded-full border border-[var(--accent-border)] bg-[var(--accent-soft)] px-2.5 py-1 font-mono text-[11px] font-medium tabular-nums text-[var(--accent-starlight)] hover:bg-[var(--accent-primary)]/25 transition-colors"
          >
            <Timer className="w-3 h-3 animate-pulse" />
            <span>
              {focusMinutes}:{focusSeconds}
            </span>
          </Link>
        )}

        <Tooltip content="Search and command palette (Ctrl+K)">
          <button
            type="button"
            onClick={() => setCommandPaletteOpen(true)}
            className="inline-flex h-8 items-center gap-2 rounded-[var(--radius-sm)] border border-[var(--border-primary)] bg-[var(--bg-elevated)]/90 px-2.5 sm:px-3 text-xs text-[var(--text-secondary)] hover:border-[var(--border-active)] hover:text-[var(--text-primary)] transition-colors cursor-pointer"
          >
            <Search className="w-3.5 h-3.5 text-[var(--text-muted)]" />
            <span className="hidden md:inline">Search workspace…</span>
            <KbdPill className="hidden sm:inline-flex ml-1">Ctrl K</KbdPill>
          </button>
        </Tooltip>

        <Tooltip content={`Presentation mode: ${VISUAL_MODE_LABELS[visualMode]} (click to cycle Focus / Celestial / Immersive)`}>
          <button
            type="button"
            aria-label={`Presentation mode: ${VISUAL_MODE_LABELS[visualMode]}`}
            onClick={cycleVisualMode}
            className="hidden xl:inline-flex h-8 items-center gap-1.5 rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-elevated)]/70 px-2.5 text-[11.5px] font-medium text-[var(--text-secondary)] hover:border-[var(--border-active)] hover:text-[var(--text-primary)] transition-colors cursor-pointer"
          >
            {visualMode === 'focus' ? (
              <Eye className="w-3.5 h-3.5 text-[var(--text-muted)]" />
            ) : (
              <Sparkles
                className={`w-3.5 h-3.5 ${
                  visualMode === 'immersive'
                    ? 'text-[var(--accent-cyan)]'
                    : 'text-[var(--accent-starlight)]'
                }`}
              />
            )}
            <span>{VISUAL_MODE_LABELS[visualMode]}</span>
          </button>
        </Tooltip>

        <Button
          size="xs"
          variant="primary"
          icon={<Plus className="w-3.5 h-3.5" />}
          onClick={() => setQuickCaptureOpen(true)}
          className="h-8 px-2.5 sm:px-3"
        >
          <span className="hidden sm:inline">Quick Capture</span>
        </Button>

        <Tooltip content={isDark ? 'Switch to Light theme' : 'Switch to Midnight Dark theme'}>
          <button
            type="button"
            aria-label={isDark ? 'Switch to Light theme' : 'Switch to Midnight Dark theme'}
            onClick={toggleTheme}
            className="inline-flex h-8 w-8 items-center justify-center rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-elevated)]/70 text-[var(--text-secondary)] hover:border-[var(--border-active)] hover:text-[var(--text-primary)] transition-colors cursor-pointer"
          >
            {isDark ? <Sun className="w-3.5 h-3.5" /> : <Moon className="w-3.5 h-3.5" />}
          </button>
        </Tooltip>

        <Tooltip content="Toggle contextual inspector (Ctrl+I)">
          <button
            type="button"
            aria-label={inspectorOpen ? 'Close contextual inspector' : 'Open contextual inspector'}
            onClick={() => setInspectorOpen(!inspectorOpen)}
            className={`inline-flex h-8 w-8 items-center justify-center rounded-[var(--radius-sm)] border transition-colors cursor-pointer ${
              inspectorOpen
                ? 'border-[var(--accent-border)] bg-[var(--accent-soft)] text-[var(--accent-starlight)]'
                : 'border-[var(--border-subtle)] bg-[var(--bg-elevated)]/70 text-[var(--text-secondary)] hover:border-[var(--border-active)] hover:text-[var(--text-primary)]'
            }`}
          >
            {inspectorOpen ? (
              <PanelRightClose className="w-3.5 h-3.5" />
            ) : (
              <PanelRightOpen className="w-3.5 h-3.5" />
            )}
          </button>
        </Tooltip>
      </div>
    </header>
  );
}
