import { routes } from '@/utils/entityRoutes';
import { useQuery } from '@tanstack/react-query';
import { serverMode } from '@/services/workspace';
import { request } from '@/services/workspaceApi';
import type { EntityType } from '@/types/domain';
import { useEffect, useMemo, useState, type ReactNode } from 'react';
import * as DialogPrimitive from '@radix-ui/react-dialog';
import {
  ArrowRight,
  Clock,
  Compass,
  Eye,
  FilePlus2,
  Moon,
  Plus,
  Search,
  Sparkles,
  Sun,
  Timer,
  X,
} from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { ROUTE_REGISTRY } from '@/app/routeRegistry';
import { Badge } from '@/components/ui/Badge';
import { KbdPill } from '@/components/ui/SpatialSurface';
import {
  useUpdatePreferences,
  useWorkspacePreferences,
  useWorkspaceSnapshot,
} from '@/hooks/useWorkspaceData';
import { useFocusStore } from '@/stores/useFocusStore';
import { useUIStore } from '@/stores/useUIStore';
import { highlightTextSegments, searchWorkspaceSnapshot } from '@/utils/search';

interface CommandAction {
  id: string;
  label: string;
  subtitle?: string;
  group: 'Action' | 'Presentation' | 'Navigate' | 'Record' | 'Recent';
  keywords?: string;
  icon?: ReactNode;
  run: () => void;
}

type Match = {
  entityType: EntityType;
  entityId: string;
  title: string;
  subtitle?: string;
  snippet?: string;
};

export function CommandPalette() {
  const navigate = useNavigate();
  const open = useUIStore((s) => s.commandPaletteOpen);
  const setOpen = useUIStore((s) => s.setCommandPaletteOpen);
  const setQuickCaptureOpen = useUIStore((s) => s.setQuickCaptureOpen);
  const setVisualMode = useUIStore((s) => s.setVisualMode);
  const recentSearches = useUIStore((s) => s.recentSearches);
  const recentOpened = useUIStore((s) => s.recentOpened);
  const addRecentSearch = useUIStore((s) => s.addRecentSearch);
  const recordRecentOpened = useUIStore((s) => s.recordRecentOpened);
  const startFocus = useFocusStore((s) => s.start);
  const configureFocus = useFocusStore((s) => s.configure);

  const { data: snapshot } = useWorkspaceSnapshot();
  const { data: prefs } = useWorkspacePreferences();
  const updatePrefs = useUpdatePreferences();

  const [query, setQuery] = useState('');
  const [debouncedQuery, setDebouncedQuery] = useState('');
  const [selectedIndex, setSelectedIndex] = useState(0);

  useEffect(() => {
    const timer = setTimeout(() => setDebouncedQuery(query), 120);
    return () => clearTimeout(timer);
  }, [query]);

  useEffect(() => {
    if (!open) {
      setQuery('');
      setDebouncedQuery('');
      setSelectedIndex(0);
    }
  }, [open]);

  const quickCommands = useMemo<CommandAction[]>(() => {
    const baseActions: CommandAction[] = [
      {
        id: 'act-capture',
        label: 'Quick Capture (URL, Note, Task, File)',
        subtitle: 'Add to Inbox or create a quick entry',
        group: 'Action',
        keywords: 'new add capture inbox url file',
        icon: <Plus className="w-3.5 h-3.5 text-[var(--accent-starlight)]" />,
        run: () => setQuickCaptureOpen(true),
      },
      {
        id: 'act-new-note',
        label: 'New Knowledge Note',
        subtitle: 'Create a new rich-text note page',
        group: 'Action',
        keywords: 'create note page markdown math latex',
        icon: <FilePlus2 className="w-3.5 h-3.5 text-[var(--accent-cyan)]" />,
        run: () => navigate('/knowledge/notes?new=1'),
      },
      {
        id: 'act-focus-start',
        label: 'Start 25m Focus Session',
        subtitle: 'Begin a deep-work Pomodoro timer',
        group: 'Action',
        keywords: 'timer pomodoro focus start deep work',
        icon: <Timer className="w-3.5 h-3.5 text-[var(--status-success)]" />,
        run: () => {
          configureFocus({ focusDurationMinutes: 25 });
          startFocus();
          navigate('/execution/focus');
        },
      },
      {
        id: 'pres-focus',
        label: 'Switch to Focus Mode',
        subtitle: 'Minimal ambient effects and distraction-free contrast',
        group: 'Presentation',
        keywords: 'mode focus quiet calm presentation minimal',
        icon: <Eye className="w-3.5 h-3.5 text-[var(--text-secondary)]" />,
        run: () => setVisualMode('focus'),
      },
      {
        id: 'pres-celestial',
        label: 'Switch to Celestial Mode',
        subtitle: 'Default spatial glass, subtle lighting and particles',
        group: 'Presentation',
        keywords: 'mode celestial default spatial',
        icon: <Sparkles className="w-3.5 h-3.5 text-[var(--accent-starlight)]" />,
        run: () => setVisualMode('celestial'),
      },
      {
        id: 'pres-immersive',
        label: 'Switch to Immersive Mode',
        subtitle: 'Expanded spatial depth and particle formations',
        group: 'Presentation',
        keywords: 'mode immersive spatial particle morph',
        icon: <Sparkles className="w-3.5 h-3.5 text-[var(--accent-cyan)]" />,
        run: () => setVisualMode('immersive'),
      },
      {
        id: 'pres-theme',
        label: prefs?.theme === 'light' ? 'Switch to Celestial Dark Theme' : 'Switch to Astral Light Theme',
        subtitle: 'Toggle surface polarity',
        group: 'Presentation',
        keywords: 'theme dark light appearance contrast',
        icon:
          prefs?.theme === 'light' ? (
            <Moon className="w-3.5 h-3.5 text-[var(--accent-starlight)]" />
          ) : (
            <Sun className="w-3.5 h-3.5 text-[var(--status-warning)]" />
          ),
        run: () => updatePrefs.mutate({ theme: prefs?.theme === 'light' ? 'dark' : 'light' }),
      },
    ];

    const routeNavActions: CommandAction[] = ROUTE_REGISTRY.map((entry) => {
      const Icon = entry.icon;
      return {
        id: `nav-${entry.id}`,
        label: `Go to ${entry.label}`,
        subtitle: entry.groupLabel,
        group: 'Navigate',
        keywords: [entry.label, entry.groupLabel, ...(entry.keywords ?? [])].join(' '),
        icon: <Icon className="w-3.5 h-3.5 text-[var(--text-muted)]" />,
        run: () => navigate(entry.to),
      };
    });

    return [...baseActions, ...routeNavActions];
  }, [navigate, prefs?.theme, setQuickCaptureOpen, setVisualMode, configureFocus, startFocus, updatePrefs]);

  const filteredCommands = useMemo(() => {
    const q = debouncedQuery.trim().toLowerCase();
    if (!q) return quickCommands.slice(0, 12);
    return quickCommands.filter(
      (c) =>
        c.label.toLowerCase().includes(q) ||
        c.group.toLowerCase().includes(q) ||
        c.keywords?.toLowerCase().includes(q) ||
        c.subtitle?.toLowerCase().includes(q),
    );
  }, [debouncedQuery, quickCommands]);

  const remote = useQuery({
    queryKey: ['server', 'search', query],
    enabled: serverMode && open && Boolean(query.trim()),
    retry: false,
    queryFn: ({ signal }) =>
      request<{ items: Match[] }>('search?limit=24&q=' + encodeURIComponent(query.trim()), {
        signal,
      }),
  });

  const searchResults = useMemo(() => {
    if (serverMode) {
      return (remote.data?.items ?? [])
        .filter((item) => Object.hasOwn(routes, item.entityType))
        .map((item) => ({
          ...item,
          id: item.entityId,
          subtitle: item.subtitle || item.snippet,
          route: routes[item.entityType] + encodeURIComponent(item.entityId),
        }));
    }
    if (!snapshot || !debouncedQuery.trim()) return [];
    return searchWorkspaceSnapshot(snapshot, debouncedQuery, 24);
  }, [snapshot, debouncedQuery, remote.data]);

  const flattenedItems = useMemo(() => {
    const list: CommandAction[] = [];
    for (const cmd of filteredCommands) list.push(cmd);
    for (const hit of searchResults) {
      list.push({
        id: `hit-${hit.entityType}-${hit.id}`,
        label: hit.title,
        subtitle: hit.subtitle,
        group: 'Record',
        run: () => {
          if (debouncedQuery.trim()) addRecentSearch(debouncedQuery.trim());
          recordRecentOpened({
            type: hit.entityType,
            id: hit.id,
            title: hit.title,
            route: hit.route,
          });
          navigate(hit.route);
        },
      });
    }
    if (!debouncedQuery.trim()) {
      for (const rec of recentOpened.slice(0, 5)) {
        list.push({
          id: `rec-${rec.type}-${rec.id}`,
          label: rec.title,
          subtitle: rec.type.replace('_', ' '),
          group: 'Recent',
          run: () => navigate(rec.route),
        });
      }
    }
    return list;
  }, [
    filteredCommands,
    searchResults,
    debouncedQuery,
    recentOpened,
    addRecentSearch,
    recordRecentOpened,
    navigate,
  ]);

  useEffect(() => {
    setSelectedIndex(0);
  }, [flattenedItems.length, debouncedQuery]);

  const executeItem = (action: CommandAction) => {
    setOpen(false);
    action.run();
  };

  return (
    <DialogPrimitive.Root open={open} onOpenChange={setOpen}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay
          className="sirius-overlay-animate fixed inset-0 z-[55] bg-[var(--bg-scrim)]"
          style={{ backdropFilter: 'blur(4px)' }}
        />
        <DialogPrimitive.Content
          aria-label="Global Search and Command Palette"
          onKeyDown={(e) => {
            if (e.key === 'ArrowDown') {
              e.preventDefault();
              setSelectedIndex((prev) =>
                flattenedItems.length === 0 ? 0 : (prev + 1) % flattenedItems.length,
              );
            } else if (e.key === 'ArrowUp') {
              e.preventDefault();
              setSelectedIndex((prev) =>
                flattenedItems.length === 0
                  ? 0
                  : (prev - 1 + flattenedItems.length) % flattenedItems.length,
              );
            } else if (e.key === 'Enter' && flattenedItems[selectedIndex]) {
              e.preventDefault();
              executeItem(flattenedItems[selectedIndex]);
            }
          }}
          className="sirius-palette-animate celestial-surface-modal fixed left-1/2 top-[11vh] z-[56] w-[94vw] max-w-2xl -translate-x-1/2 rounded-[var(--radius-lg)] overflow-hidden focus:outline-none"
        >
          <DialogPrimitive.Title className="sr-only">
            SiriusOS Command Palette
          </DialogPrimitive.Title>
          <DialogPrimitive.Description className="sr-only">
            Search across workspace entities or execute navigation, presentation, and quick commands.
          </DialogPrimitive.Description>

          {/* Search Bar Header */}
          <div className="flex items-center gap-2.5 border-b border-[var(--border-subtle)] px-4 py-3">
            <Search className="w-4 h-4 text-[var(--accent-starlight)] shrink-0" />
            <input
              autoFocus
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search resources, notes, tasks, projects, topics, or type a command…"
              aria-label="Search workspace and commands"
              className="flex-1 bg-transparent text-[14px] text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:outline-none"
            />
            {query && (
              <button
                type="button"
                aria-label="Clear search query"
                onClick={() => setQuery('')}
                className="text-[var(--text-muted)] hover:text-[var(--text-primary)] p-1 rounded-[var(--radius-xs)] hover:bg-[var(--bg-hover)] cursor-pointer"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            )}
            <KbdPill>Esc</KbdPill>
          </div>

          {/* Command & Search Results Body */}
          <div className="max-h-[58vh] overflow-y-auto p-2.5 space-y-3">
            {!debouncedQuery.trim() && recentSearches.length > 0 && (
              <div className="px-2 pt-0.5 flex flex-wrap items-center gap-1.5">
                <span className="text-[11px] text-[var(--text-muted)] mr-1">Recent searches:</span>
                {recentSearches.map((qItem) => (
                  <button
                    key={qItem}
                    type="button"
                    onClick={() => setQuery(qItem)}
                    className="rounded-full border border-[var(--border-primary)] bg-[var(--bg-elevated)] px-2.5 py-0.5 text-[11px] text-[var(--text-secondary)] hover:border-[var(--border-active)] hover:text-[var(--text-primary)] cursor-pointer"
                  >
                    {qItem}
                  </button>
                ))}
              </div>
            )}

            {filteredCommands.length > 0 && (
              <div>
                <div className="px-2.5 py-1 text-[10.5px] font-semibold uppercase tracking-[0.08em] text-[var(--text-muted)]">
                  Commands & Navigation
                </div>
                <div className="space-y-0.5">
                  {filteredCommands.map((cmd, idx) => {
                    const isSelected = idx === selectedIndex;
                    return (
                      <button
                        key={cmd.id}
                        type="button"
                        onClick={() => executeItem(cmd)}
                        onMouseEnter={() => setSelectedIndex(idx)}
                        className={`flex w-full items-center justify-between gap-3 rounded-[var(--radius-sm)] px-3 py-2 text-left text-xs transition-colors cursor-pointer ${
                          isSelected
                            ? 'bg-[var(--bg-active)] text-[var(--text-primary)]'
                            : 'text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]'
                        }`}
                      >
                        <div className="flex items-center gap-2.5 min-w-0">
                          {cmd.icon ?? <Compass className="w-3.5 h-3.5 text-[var(--text-muted)] shrink-0" />}
                          <div className="min-w-0">
                            <div className="font-medium truncate text-[var(--text-primary)]">
                              {cmd.label}
                            </div>
                            {cmd.subtitle && (
                              <div className="text-[11px] text-[var(--text-muted)] truncate">
                                {cmd.subtitle}
                              </div>
                            )}
                          </div>
                        </div>
                        <Badge variant={cmd.group === 'Presentation' ? 'accent' : 'neutral'}>
                          {cmd.group}
                        </Badge>
                      </button>
                    );
                  })}
                </div>
              </div>
            )}

            {debouncedQuery.trim() && (
              <div>
                <div className="px-2.5 py-1 text-[10.5px] font-semibold uppercase tracking-[0.08em] text-[var(--text-muted)]">
                  Matching Records ({searchResults.length})
                </div>
                {serverMode && remote.isError ? (
                  <button
                    type="button"
                    onClick={() => void remote.refetch()}
                    className="px-3 py-2 text-xs text-[var(--status-error)] hover:underline cursor-pointer"
                  >
                    Search unavailable. Retry
                  </button>
                ) : serverMode && remote.isFetching ? (
                  <p role="status" className="px-3 py-2 text-xs text-[var(--text-muted)]">
                    Searching workspace…
                  </p>
                ) : searchResults.length === 0 ? (
                  <p className="px-3 py-2.5 text-xs text-[var(--text-muted)]">
                    No matching workspace records for "{debouncedQuery}".
                  </p>
                ) : (
                  <div className="space-y-0.5">
                    {searchResults.map((hit, hitIdx) => {
                      const flatIdx = filteredCommands.length + hitIdx;
                      const isSelected = flatIdx === selectedIndex;
                      const action = flattenedItems[flatIdx];
                      const segments = highlightTextSegments(hit.title, debouncedQuery);
                      return (
                        <button
                          key={`${hit.entityType}-${hit.id}`}
                          type="button"
                          onClick={() => action && executeItem(action)}
                          onMouseEnter={() => setSelectedIndex(flatIdx)}
                          className={`flex w-full items-center justify-between gap-3 rounded-[var(--radius-sm)] px-3 py-2 text-left text-xs transition-colors cursor-pointer ${
                            isSelected
                              ? 'bg-[var(--bg-active)] text-[var(--text-primary)]'
                              : 'text-[var(--text-secondary)] hover:bg-[var(--bg-hover)]'
                          }`}
                        >
                          <div className="min-w-0 flex-1">
                            <div className="font-medium text-[var(--text-primary)] truncate">
                              {segments.map((seg, sIdx) =>
                                seg.match ? (
                                  <mark
                                    key={sIdx}
                                    className="bg-[var(--accent-soft)] text-[var(--accent-starlight)] rounded px-0.5"
                                  >
                                    {seg.text}
                                  </mark>
                                ) : (
                                  <span key={sIdx}>{seg.text}</span>
                                ),
                              )}
                            </div>
                            {hit.subtitle && (
                              <div className="text-[11px] text-[var(--text-muted)] truncate mt-0.5">
                                {hit.subtitle}
                              </div>
                            )}
                          </div>
                          <div className="flex items-center gap-1.5 shrink-0">
                            <Badge variant="accent">{hit.entityType.replace('_', ' ')}</Badge>
                            <ArrowRight className="w-3.5 h-3.5 text-[var(--text-muted)]" />
                          </div>
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>
            )}

            {!debouncedQuery.trim() && recentOpened.length > 0 && (
              <div>
                <div className="px-2.5 py-1 text-[10.5px] font-semibold uppercase tracking-[0.08em] text-[var(--text-muted)]">
                  Recently Opened
                </div>
                <div className="space-y-0.5">
                  {recentOpened.slice(0, 5).map((rec, rIdx) => {
                    const flatIdx = filteredCommands.length + rIdx;
                    const isSelected = flatIdx === selectedIndex;
                    return (
                      <button
                        key={`${rec.type}:${rec.id}`}
                        type="button"
                        onClick={() => {
                          setOpen(false);
                          navigate(rec.route);
                        }}
                        onMouseEnter={() => setSelectedIndex(flatIdx)}
                        className={`flex w-full items-center justify-between gap-2 rounded-[var(--radius-sm)] px-3 py-1.5 text-left text-xs cursor-pointer ${
                          isSelected
                            ? 'bg-[var(--bg-active)] text-[var(--text-primary)]'
                            : 'text-[var(--text-secondary)] hover:bg-[var(--bg-hover)]'
                        }`}
                      >
                        <div className="flex items-center gap-2 min-w-0">
                          <Clock className="w-3.5 h-3.5 text-[var(--text-muted)] shrink-0" />
                          <span className="truncate text-[var(--text-primary)]">{rec.title}</span>
                        </div>
                        <Badge variant="neutral">{rec.type.replace('_', ' ')}</Badge>
                      </button>
                    );
                  })}
                </div>
              </div>
            )}
          </div>

          <div className="flex items-center justify-between border-t border-[var(--border-subtle)] bg-[var(--bg-elevated)]/80 px-3.5 py-2 text-[11px] text-[var(--text-muted)]">
            <span className="flex items-center gap-2">
              <KbdPill>↑</KbdPill>
              <KbdPill>↓</KbdPill>
              <span>Navigate</span>
              <KbdPill>Enter</KbdPill>
              <span>Execute</span>
            </span>
            <span>Ctrl+K · SiriusOS Celestial</span>
          </div>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
