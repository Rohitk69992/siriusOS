import { useQuery } from '@tanstack/react-query';
import { serverMode } from '@/services/workspace';
import { request } from '@/services/workspaceApi';
import type { EntityType } from '@/types/domain';
import { useEffect, useMemo, useState } from 'react';
import * as DialogPrimitive from '@radix-ui/react-dialog';
import { useNavigate } from 'react-router-dom';
import {
  ArrowRight,
  Bookmark,
  CheckSquare,
  Clock,
  FilePlus2,
  FolderKanban,
  Library,
  Moon,
  Plus,
  Search,
  Sparkles,
  Sun,
} from 'lucide-react';
import {
  useUpdatePreferences,
  useWorkspacePreferences,
  useWorkspaceSnapshot,
} from '@/hooks/useWorkspaceData';
import { useUIStore } from '@/stores/useUIStore';
import { highlightTextSegments, searchWorkspaceSnapshot } from '@/utils/search';

interface CommandAction {
  id: string;
  label: string;
  category: string;
  shortcut?: string;
  icon: React.ReactNode;
  run: () => void;
}

const routes: Record<EntityType,string> = {
  note:'/knowledge/notes/',resource:'/knowledge/vault/',project:'/execution/projects/',
  task:'/execution/tasks?task=',goal:'/learning/goals?goal=',learning_topic:'/learning?topic=',
  learning_track:'/learning?track=',database:'/knowledge/databases?db=',attachment:'/knowledge/library?item=',
  calendar_event:'/execution/calendar?event=',inbox:'/inbox?item=',collection:'/knowledge/vault?collection=',
};
type Match = {entityType: EntityType; entityId:string; title:string; subtitle?:string; snippet?:string};

export function CommandPalette() {
  const navigate = useNavigate();
  const open = useUIStore((s) => s.commandPaletteOpen);
  const setOpen = useUIStore((s) => s.setCommandPaletteOpen);
  const setQuickCaptureOpen = useUIStore((s) => s.setQuickCaptureOpen);
  const recentSearches = useUIStore((s) => s.recentSearches);
  const recentOpened = useUIStore((s) => s.recentOpened);
  const addRecentSearch = useUIStore((s) => s.addRecentSearch);
  const recordRecentOpened = useUIStore((s) => s.recordRecentOpened);

  const { data: snapshot } = useWorkspaceSnapshot();
  const { data: prefs } = useWorkspacePreferences();
  const updatePrefs = useUpdatePreferences();

  const [rawQuery, setRawQuery] = useState('');
  const [debouncedQuery, setDebouncedQuery] = useState('');
  const [activeIndex, setActiveIndex] = useState(0);

  useEffect(() => {
    const id = setTimeout(() => setDebouncedQuery(rawQuery), 100);
    return () => clearTimeout(id);
  }, [rawQuery]);

  useEffect(() => {
    if (open) {
      setRawQuery('');
      setDebouncedQuery('');
      setActiveIndex(0);
    }
  }, [open]);

  const quickActions: CommandAction[] = useMemo(
    () => [
      {
        id: 'act-capture',
        label: 'Quick Capture (URL, Note, Task, File)',
        category: 'Quick Actions',
        shortcut: 'Ctrl+Shift+K',
        icon: <Plus className="w-4 h-4" />,
        run: () => {
          setOpen(false);
          setQuickCaptureOpen(true);
        },
      },
      {
        id: 'act-new-task',
        label: 'Create Task',
        category: 'Quick Actions',
        shortcut: 'Alt+T',
        icon: <CheckSquare className="w-4 h-4" />,
        run: () => {
          setOpen(false);
          navigate('/execution/tasks?new=1');
        },
      },
      {
        id: 'act-new-note',
        label: 'Create Note',
        category: 'Quick Actions',
        shortcut: 'Alt+N',
        icon: <FilePlus2 className="w-4 h-4" />,
        run: () => {
          setOpen(false);
          navigate('/knowledge/notes?new=1');
        },
      },
      {
        id: 'act-new-res',
        label: 'Save Resource to Knowledge Vault',
        category: 'Quick Actions',
        icon: <Bookmark className="w-4 h-4" />,
        run: () => {
          setOpen(false);
          navigate('/knowledge/vault?new=1');
        },
      },
      {
        id: 'act-upload',
        label: 'Upload Document to Digital Library',
        category: 'Quick Actions',
        icon: <Library className="w-4 h-4" />,
        run: () => {
          setOpen(false);
          navigate('/knowledge/library');
        },
      },
      {
        id: 'act-focus',
        label: 'Start Focus Session',
        category: 'Quick Actions',
        shortcut: 'Alt+F',
        icon: <Clock className="w-4 h-4" />,
        run: () => {
          setOpen(false);
          navigate('/execution/focus');
        },
      },
      {
        id: 'act-projects',
        label: 'Open Projects Workspace',
        category: 'Navigation',
        icon: <FolderKanban className="w-4 h-4" />,
        run: () => {
          setOpen(false);
          navigate('/execution/projects');
        },
      },
      {
        id: 'act-theme',
        label:
          prefs?.theme === 'light'
            ? 'Switch Appearance to Midnight Dark'
            : 'Switch Appearance to Light Mode',
        category: 'Preferences',
        icon: prefs?.theme === 'light' ? <Moon className="w-4 h-4" /> : <Sun className="w-4 h-4" />,
        run: () => {
          updatePrefs.mutate({ theme: prefs?.theme === 'light' ? 'dark' : 'light' });
          setOpen(false);
        },
      },
    ],
    [navigate, prefs?.theme, setOpen, setQuickCaptureOpen, updatePrefs],
  );

  const query = debouncedQuery.trim();
  const remote = useQuery({
    queryKey:['server','search',query],
    enabled:serverMode && open && Boolean(query),
    retry:false,
    queryFn: ({signal})=>request<{items:Match[]}>('search?limit=24&q='+encodeURIComponent(query),{signal}),
  });
  const searchResults = useMemo(() => {
    if (serverMode) return (remote.data?.items ?? []).filter(item=>Object.hasOwn(routes,item.entityType))
      .map(item=>({...item,id:item.entityId,subtitle:item.subtitle || item.snippet,
        route:routes[item.entityType]+encodeURIComponent(item.entityId)}));
    if (!snapshot || !debouncedQuery.trim()) return [];
    return searchWorkspaceSnapshot(snapshot, debouncedQuery, 24);
  }, [snapshot, debouncedQuery,remote.data]);

  const filteredActions = useMemo(() => {
    const q = debouncedQuery.trim().toLowerCase();
    if (!q) return quickActions;
    return quickActions.filter(
      (a) => a.label.toLowerCase().includes(q) || a.category.toLowerCase().includes(q),
    );
  }, [quickActions, debouncedQuery]);

  const selectableItems = useMemo(() => {
    const list: Array<{ key: string; run: () => void }> = [];
    for (const r of searchResults) {
      list.push({
        key: `res:${r.entityType}:${r.id}`,
        run: () => {
          if (debouncedQuery.trim()) addRecentSearch(debouncedQuery.trim());
          recordRecentOpened({
            type: r.entityType,
            id: r.id,
            title: r.title,
            route: r.route,
          });
          setOpen(false);
          navigate(r.route);
        },
      });
    }
    for (const a of filteredActions) {
      list.push({ key: `act:${a.id}`, run: a.run });
    }
    return list;
  }, [
    searchResults,
    filteredActions,
    debouncedQuery,
    addRecentSearch,
    recordRecentOpened,
    setOpen,
    navigate,
  ]);

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setActiveIndex((prev) => (selectableItems.length === 0 ? 0 : (prev + 1) % selectableItems.length));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActiveIndex((prev) =>
        selectableItems.length === 0
          ? 0
          : (prev - 1 + selectableItems.length) % selectableItems.length,
      );
    } else if (e.key === 'Enter' && selectableItems[activeIndex]) {
      e.preventDefault();
      selectableItems[activeIndex].run();
    }
  };

  const renderHighlighted = (text: string) =>
    highlightTextSegments(text, debouncedQuery).map((seg, idx) =>
      seg.match ? (
        <mark
          key={idx}
          className="bg-[var(--accent-soft)] text-[var(--accent-primary)] rounded-[2px] px-0.5"
        >
          {seg.text}
        </mark>
      ) : (
        <span key={idx}>{seg.text}</span>
      ),
    );

  return (
    <DialogPrimitive.Root open={open} onOpenChange={setOpen}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="sirius-overlay-animate fixed inset-0 z-50 bg-black/60 backdrop-blur-[1px]" />
        <DialogPrimitive.Content
          aria-label="Global Search and Command Palette"
          onKeyDown={handleKeyDown}
          className="sirius-palette-animate fixed left-1/2 top-[12%] z-50 w-[min(640px,calc(100vw-24px))] -translate-x-1/2 rounded-[10px] border border-[var(--border-primary)] bg-[var(--bg-surface)] shadow-[var(--shadow-md)] overflow-hidden focus:outline-none"
        >
          <DialogPrimitive.Title className="sr-only">
            SiriusOS Command Palette
          </DialogPrimitive.Title>
          <DialogPrimitive.Description className="sr-only">
            Search across workspace records or execute quick commands.
          </DialogPrimitive.Description>

          <div className="flex items-center gap-2.5 border-b border-[var(--border-primary)] px-3.5 py-2.5">
            <Search className="w-4 h-4 text-[var(--text-muted)] shrink-0" aria-hidden="true" />
            <input
              autoFocus
              type="text"
              value={rawQuery}
              onChange={(e) => {
                setRawQuery(e.target.value);
                setActiveIndex(0);
              }}
              placeholder="Search resources, notes, tasks, projects, topics, or type a command…"
              aria-label="Search workspace and commands"
              className="flex-1 bg-transparent text-[14px] text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:outline-none"
            />
            <kbd className="rounded border border-[var(--border-primary)] bg-[var(--bg-elevated)] px-1.5 py-0.5 font-mono text-[10px] text-[var(--text-muted)]">
              ESC
            </kbd>
          </div>

          <div className="max-h-[60vh] overflow-y-auto p-2 space-y-3">
            {!debouncedQuery.trim() && (recentSearches.length > 0 || recentOpened.length > 0) && (
              <div className="space-y-2 px-1">
                {recentSearches.length > 0 && (
                  <div>
                    <div className="text-[10.5px] font-semibold uppercase tracking-wider text-[var(--text-muted)] mb-1">
                      Recent Searches
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {recentSearches.map((q) => (
                        <button
                          key={q}
                          type="button"
                          onClick={() => setRawQuery(q)}
                          className="rounded-[5px] border border-[var(--border-primary)] bg-[var(--bg-elevated)] px-2 py-0.5 text-xs text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
                        >
                          {q}
                        </button>
                      ))}
                    </div>
                  </div>
                )}
                {recentOpened.length > 0 && (
                  <div>
                    <div className="text-[10.5px] font-semibold uppercase tracking-wider text-[var(--text-muted)] mb-1">
                      Recently Opened
                    </div>
                    <div className="space-y-0.5">
                      {recentOpened.slice(0, 3).map((item) => (
                        <button
                          key={`${item.type}:${item.id}`}
                          type="button"
                          onClick={() => {
                            setOpen(false);
                            navigate(item.route);
                          }}
                          className="flex w-full items-center justify-between rounded-[6px] px-2 py-1.5 text-left text-xs text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
                        >
                          <span className="truncate">{item.title}</span>
                          <span className="font-mono text-[10.5px] text-[var(--text-muted)] uppercase">
                            {item.type}
                          </span>
                        </button>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}

            {debouncedQuery.trim() && (
              <div>
                <div className="px-2 py-1 text-[10.5px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                  Matching Records ({searchResults.length})
                </div>
                {serverMode && remote.isError ? <button onClick={()=>void remote.refetch()}>Search unavailable. Retry</button>
                  : serverMode && remote.isFetching ? <p role="status">Searching…</p> : searchResults.length === 0 ? (
                  <p className="px-2 py-2 text-xs text-[var(--text-muted)]">
                    No matching workspace records for "{debouncedQuery}".
                  </p>
                ) : (
                  <ul className="space-y-0.5">
                    {searchResults.map((r, idx) => {
                      const isActive = idx === activeIndex;
                      return (
                        <li key={`${r.entityType}:${r.id}`}>
                          <button
                            type="button"
                            onClick={() => selectableItems[idx]?.run()}
                            className={`flex w-full items-center justify-between gap-3 rounded-[6px] px-2.5 py-2 text-left cursor-pointer ${
                              isActive
                                ? 'bg-[var(--accent-soft)] text-[var(--text-primary)]'
                                : 'hover:bg-[var(--bg-hover)] text-[var(--text-primary)]'
                            }`}
                          >
                            <div className="min-w-0">
                              <div className="text-[13px] font-medium truncate">
                                {renderHighlighted(r.title)}
                              </div>
                              <div className="text-[11.5px] text-[var(--text-muted)] truncate">
                                {r.subtitle}
                              </div>
                            </div>
                            <span className="inline-flex items-center gap-1 font-mono text-[10.5px] text-[var(--text-muted)] shrink-0 uppercase">
                              {r.entityType.replace('_', ' ')}
                              <ArrowRight className="w-3 h-3" />
                            </span>
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </div>
            )}

            <div>
              <div className="px-2 py-1 text-[10.5px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                Quick Actions
              </div>
              <ul className="space-y-0.5">
                {filteredActions.map((action, idx) => {
                  const globalIdx = searchResults.length + idx;
                  const isActive = globalIdx === activeIndex;
                  return (
                    <li key={action.id}>
                      <button
                        type="button"
                        onClick={action.run}
                        className={`flex w-full items-center justify-between gap-2 rounded-[6px] px-2.5 py-1.5 text-left text-[13px] cursor-pointer ${
                          isActive
                            ? 'bg-[var(--accent-soft)] text-[var(--text-primary)]'
                            : 'text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]'
                        }`}
                      >
                        <span className="flex items-center gap-2.5">
                          <span className="text-[var(--accent-primary)]">{action.icon}</span>
                          <span>{action.label}</span>
                        </span>
                        {action.shortcut && (
                          <kbd className="font-mono text-[10.5px] text-[var(--text-muted)]">
                            {action.shortcut}
                          </kbd>
                        )}
                      </button>
                    </li>
                  );
                })}
              </ul>
            </div>
          </div>

          <div className="flex items-center justify-between border-t border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-3 py-1.5 text-[11px] text-[var(--text-muted)]">
            <span className="inline-flex items-center gap-1">
              <Sparkles className="w-3 h-3 text-[var(--accent-primary)]" />
              Local indexed search (no external AI calls)
            </span>
            <span>↑↓ Navigate · Enter Open</span>
          </div>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
