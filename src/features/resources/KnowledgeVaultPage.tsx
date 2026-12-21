import { useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  Download,
  Edit2,
  ExternalLink,
  Kanban,
  LayoutGrid,
  List,
  Plus,
  Printer,
  RotateCcw,
  Star,
  Table as TableIcon,
  Trash2,
} from 'lucide-react';
import { PriorityBadge, ResourceStatusBadge } from '@/components/shared/StatusBadge';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { Input, NativeSelect } from '@/components/ui/Input';
import { SpatialSurface } from '@/components/ui/SpatialSurface';
import {
  ContextualActions,
  ItemRow,
  MinimalEmptyState,
  PageHeader,
  SectionDivider,
} from '@/components/ui/WorkspacePrimitives';
import { CollectionsManager } from '@/features/collections/CollectionsManager';
import {
  useWorkspaceMutation,
  useWorkspacePreferences,
  useWorkspaceSnapshot,
} from '@/hooks/useWorkspaceData';
import { useQuery } from '@tanstack/react-query';
import { resourcePage } from '@/services/serverWorkspace';
import { pages } from '@/services/workspaceApi';
import { serverMode, workspaceService } from '@/services/workspace';
import { useUIStore } from '@/stores/useUIStore';
import type { Priority, Resource, ResourceStatus } from '@/types/domain';
import type { ResourceViewMode } from '@/types/settings';
import { addDaysToDateKey, formatDateKey, getTodayDateKey } from '@/utils/dates';
import {
  exportResourcesToCsv,
  exportResourcesToMarkdown,
  triggerTextDownload,
} from '@/utils/export';
import { ResourceModal } from './ResourceModal';

const PRIORITY_RANK: Record<Priority, number> = {
  urgent: 4,
  high: 3,
  medium: 2,
  low: 1,
  none: 0,
};

const KANBAN_STATUSES: Array<{ status: ResourceStatus; label: string }> = [
  { status: 'unread', label: 'Unread' },
  { status: 'in_progress', label: 'In Progress' },
  { status: 'completed', label: 'Completed' },
  { status: 'reference', label: 'Reference' },
  { status: 'archived', label: 'Archived' },
];

export function KnowledgeVaultPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const { data: snapshot } = useWorkspaceSnapshot();
  const { data: prefs } = useWorkspacePreferences();
  const filters = useUIStore((s) => s.resourceFilters);
  const setFilters = useUIStore((s) => s.setResourceFilters);
  const resetFilters = useUIStore((s) => s.resetResourceFilters);
  const inspectItem = useUIStore((s) => s.inspectItem);
  const pushToast = useUIStore((s) => s.pushToast);

  const [viewMode, setViewMode] = useState<ResourceViewMode>(prefs?.defaultResourceView ?? 'list');
  const [modalOpen, setModalOpen] = useState(false);
  const [editingResource, setEditingResource] = useState<Resource | null>(null);
  const [savedViewName, setSavedViewName] = useState('');

  useEffect(() => {
    const colParam = searchParams.get('collection');
    if (colParam) {
      setFilters({ collectionId: colParam });
    }
    if (searchParams.get('new') === '1') {
      setEditingResource(null);
      setModalOpen(true);
      searchParams.delete('new');
      setSearchParams(searchParams, { replace: true });
    }
  }, [searchParams, setFilters, setSearchParams]);

  const updateResource = useWorkspaceMutation(
    ({ id, patch }: { id: string; patch: Partial<Resource> }) =>
      workspaceService.updateResource(id, patch),
  );
  const softDeleteResource = useWorkspaceMutation((id: string) =>
    workspaceService.softDeleteResource(id),
  );
  const restoreResource = useWorkspaceMutation((id: string) =>
    workspaceService.restoreEntity('resource', id),
  );
  const saveCustomView = useWorkspaceMutation((v: Parameters<typeof workspaceService.saveCustomView>[0]) =>
    workspaceService.saveCustomView(v),
  );

  const tz = prefs?.timezone ?? 'Asia/Kolkata';
  const df = prefs?.dateFormat ?? 'DD MMM YYYY';
  const todayKey = getTodayDateKey(tz);

  const [cursor,setCursor] = useState({filter:'',offset:0});
  const params = new URLSearchParams({includeDescendants:'true',includeArchived:String(viewMode === 'kanban')});
  for (const [field,value] of Object.entries(filters)) {
    if (field === 'favoriteOnly') {
      if (value) params.set('favorite','true');
    } else if (value && value !== 'all') params.set(field,String(value));
  }
  const filter = params.toString();
  const offset = cursor.filter === filter ? cursor.offset : 0;
  const page = useQuery({
    queryKey:['server','vault',filter,offset],enabled:serverMode,retry:false,gcTime:0,
    queryFn:({signal}) => resourcePage(filter + '&limit=40&offset=' + offset,signal),
  });
  const filteredResources = useMemo(() => {
    if (serverMode) return page.data?.items ?? [];
    if (!snapshot) return [];
    const q = filters.search.trim().toLowerCase();

    // Include child collections when filtering by a parent collection
    const allowedCollectionIds = new Set<string>();
    if (filters.collectionId !== 'all' && filters.collectionId !== 'unassigned') {
      allowedCollectionIds.add(filters.collectionId);
      let added = true;
      while (added) {
        added = false;
        for (const c of snapshot.collections) {
          if (!c.deletedAt && c.parentId && allowedCollectionIds.has(c.parentId) && !allowedCollectionIds.has(c.id)) {
            allowedCollectionIds.add(c.id);
            added = true;
          }
        }
      }
    }

    const cutoffKey =
      filters.dateRange === '7d'
        ? addDaysToDateKey(todayKey, -7)
        : filters.dateRange === '30d'
          ? addDaysToDateKey(todayKey, -30)
          : filters.dateRange === '90d'
            ? addDaysToDateKey(todayKey, -90)
            : null;

    const list = snapshot.resources.filter((r) => {
      if (r.deletedAt) return false;
      if (filters.status !== 'all' && r.status !== filters.status) return false;
      if (filters.status === 'all' && r.status === 'archived' && viewMode !== 'kanban') return false;
      if (filters.collectionId === 'unassigned' && r.collectionId !== null) return false;
      if (
        filters.collectionId !== 'all' &&
        filters.collectionId !== 'unassigned' &&
        (!r.collectionId || !allowedCollectionIds.has(r.collectionId))
      ) {
        return false;
      }
      if (filters.tagId !== 'all' && !r.tagIds.includes(filters.tagId)) return false;
      if (filters.platform !== 'all' && r.sourcePlatform !== filters.platform) return false;
      if (filters.contentType !== 'all' && r.contentType !== filters.contentType) return false;
      if (filters.priority !== 'all' && r.priority !== filters.priority) return false;
      if (filters.projectId !== 'all' && !r.relatedProjectIds.includes(filters.projectId)) return false;
      if (filters.favoriteOnly && !r.favorite) return false;
      if (cutoffKey && r.createdAt.slice(0, 10) < cutoffKey) return false;
      if (q) {
        const hay = `${r.title} ${r.url} ${r.description} ${r.personalNotes} ${r.reasonForSaving}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    list.sort((a, b) => {
      let cmp = 0;
      if (filters.sortBy === 'title') {
        cmp = a.title.localeCompare(b.title);
      } else if (filters.sortBy === 'priority') {
        cmp = PRIORITY_RANK[a.priority] - PRIORITY_RANK[b.priority];
      } else if (filters.sortBy === 'createdAt') {
        cmp = a.createdAt.localeCompare(b.createdAt);
      } else if (filters.sortBy === 'lastOpenedAt') {
        cmp = (a.lastOpenedAt ?? '').localeCompare(b.lastOpenedAt ?? '');
      } else {
        cmp = a.updatedAt.localeCompare(b.updatedAt);
      }
      return filters.sortDir === 'asc' ? cmp : -cmp;
    });

    return list;
  }, [snapshot, filters, todayKey, viewMode, page.data]);

  async function exportMatches(markdown:boolean) {
    if (!snapshot) return;
    try {
      const items = serverMode ? await pages<Resource>('resources?' + filter) : filteredResources;
      const format = markdown ? exportResourcesToMarkdown : exportResourcesToCsv;
      triggerTextDownload('siriusos-resources.' + (markdown ? 'md' : 'csv'),
        format(items,snapshot.collections,snapshot.tags), markdown ? 'text/markdown;charset=utf-8' : 'text/csv;charset=utf-8');
    } catch {
      pushToast({title:'Could not export all matches. Refresh and retry.',variant:'error'});
    }
  }

  if (!snapshot) return null;

  const tagsMap = new Map(snapshot.tags.map((t) => [t.id, t]));
  const colsMap = new Map(snapshot.collections.map((c) => [c.id, c]));
  const projects = snapshot.projects.filter((p) => !p.deletedAt);
  const savedResourceViews = snapshot.savedViews.filter((v) => v.module === 'resources');

  const handleDelete = async (r: Resource) => {
    await softDeleteResource.mutateAsync(r.id);
    pushToast({
      title: `Moved "${r.title}" to Trash`,
      variant: 'info',
      actionLabel: 'Undo',
      onAction: () => restoreResource.mutate(r.id),
    });
  };

  return (
    <div className="space-y-6 w-full">
      <div className="no-print">
        <PageHeader
          eyebrow="Curated Archive"
          title="Knowledge Vault"
          subtitle="Structured URLs, research papers, documentation references, and reading takeaways."
          actions={
            <>
              <Button
                size="sm"
                variant="ghost"
                icon={<Download className="w-3.5 h-3.5" />}
                onClick={() => void exportMatches(false)}
              >
                CSV
              </Button>
              <Button
                size="sm"
                variant="ghost"
                icon={<Download className="w-3.5 h-3.5" />}
                onClick={() => void exportMatches(true)}
              >
                Markdown
              </Button>
              <Button
                size="sm"
                variant="ghost"
                icon={<Printer className="w-3.5 h-3.5" />}
                onClick={() => window.print()}
              >
                Print / PDF
              </Button>
              <Button
                size="sm"
                variant="primary"
                icon={<Plus className="w-3.5 h-3.5" />}
                onClick={() => {
                  setEditingResource(null);
                  setModalOpen(true);
                }}
              >
                Add Resource
              </Button>
            </>
          }
        />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-[248px_minmax(0,1fr)] gap-6 items-start">
        {/* Celestial Collections & Saved Views Rail */}
        <SpatialSurface level="panel" className="p-4 space-y-4 lg:sticky lg:top-4 no-print">
          <aside className="space-y-4">
            <CollectionsManager
              selectedCollectionId={filters.collectionId}
              onSelectCollection={(id) => setFilters({ collectionId: id })}
            />

            <SectionDivider />

            <div className="space-y-2">
              <span className="text-[10.5px] font-semibold uppercase tracking-[0.08em] text-[var(--text-muted)] px-1">
                Saved Views
              </span>
              {savedResourceViews.map((sv) => (
                <button
                  key={sv.id}
                  type="button"
                  onClick={() => {
                    setFilters(sv.filters as Partial<typeof filters>);
                    if (sv.viewMode) setViewMode(sv.viewMode as ResourceViewMode);
                  }}
                  className="block w-full text-left rounded-[var(--radius-xs)] px-2 py-1 text-xs text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer truncate"
                >
                  {sv.name}
                </button>
              ))}
              <div className="flex gap-1 pt-1">
                <input
                  type="text"
                  placeholder="Save current view..."
                  value={savedViewName}
                  onChange={(e) => setSavedViewName(e.target.value)}
                  className="h-7 flex-1 min-w-0 rounded-[var(--radius-xs)] border border-[var(--border-primary)] bg-[var(--bg-surface)] px-2 text-xs text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:border-[var(--border-active)] focus:outline-none"
                />
                <Button
                  size="xs"
                  variant="ghost"
                  disabled={!savedViewName.trim()}
                  onClick={async () => {
                    await saveCustomView.mutateAsync({
                      module: 'resources',
                      name: savedViewName.trim(),
                      filters: { ...filters },
                      viewMode,
                    });
                    setSavedViewName('');
                    pushToast({ title: 'Saved custom Vault view', variant: 'success' });
                  }}
                >
                  Save
                </Button>
              </div>
            </div>
          </aside>
        </SpatialSurface>

        {/* Main Vault Surface */}
        <SpatialSurface level="workspace" className="p-4 sm:p-5 space-y-4 min-w-0">
          <div className="space-y-3 border-b border-[var(--border-subtle)] pb-3.5 no-print">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex-1 min-w-[200px]">
                <Input
                  placeholder="Search Vault titles, URLs, descriptions, notes…"
                  aria-label="Search Knowledge Vault"
                  value={filters.search}
                  onChange={(e) => setFilters({ search: e.target.value })}
                />
              </div>

              <div className="flex items-center gap-0.5 rounded-[var(--radius-sm)] border border-[var(--border-primary)] bg-[var(--bg-subtle)] p-0.5">
                {(
                  [
                    { id: 'list', label: 'List', icon: <List className="w-3.5 h-3.5" /> },
                    { id: 'table', label: 'Table', icon: <TableIcon className="w-3.5 h-3.5" /> },
                    { id: 'gallery', label: 'Gallery', icon: <LayoutGrid className="w-3.5 h-3.5" /> },
                    { id: 'kanban', label: 'Board', icon: <Kanban className="w-3.5 h-3.5" /> },
                  ] as const
                ).map((v) => (
                  <button
                    key={v.id}
                    type="button"
                    aria-label={`${v.label} view`}
                    onClick={() => setViewMode(v.id)}
                    className={`inline-flex items-center gap-1 rounded-[var(--radius-xs)] px-2 py-1 text-xs cursor-pointer transition-colors ${
                      viewMode === v.id
                        ? 'bg-[var(--bg-elevated)] text-[var(--text-primary)] font-medium shadow-[var(--shadow-sm)]'
                        : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                    }`}
                  >
                    {v.icon}
                    <span className="hidden sm:inline">{v.label}</span>
                  </button>
                ))}
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <NativeSelect
                aria-label="Filter by tag"
                value={filters.tagId}
                onChange={(e) => setFilters({ tagId: e.target.value })}
              >
                <option value="all">All Tags</option>
                {snapshot.tags.map((t) => (
                  <option key={t.id} value={t.id}>
                    #{t.name}
                  </option>
                ))}
              </NativeSelect>

              <NativeSelect
                aria-label="Filter by platform"
                value={filters.platform}
                onChange={(e) => setFilters({ platform: e.target.value as typeof filters.platform })}
              >
                <option value="all">All Platforms</option>
                <option value="youtube">YouTube</option>
                <option value="github">GitHub</option>
                <option value="arxiv">arXiv</option>
                <option value="linkedin">LinkedIn</option>
                <option value="docs">Docs</option>
                <option value="web">Web</option>
              </NativeSelect>

              <NativeSelect
                aria-label="Filter by status"
                value={filters.status}
                onChange={(e) => setFilters({ status: e.target.value as typeof filters.status })}
              >
                <option value="all">Active Statuses</option>
                <option value="unread">Unread</option>
                <option value="in_progress">In Progress</option>
                <option value="completed">Completed</option>
                <option value="reference">Reference</option>
                <option value="archived">Archived</option>
              </NativeSelect>

              <NativeSelect
                aria-label="Filter by priority"
                value={filters.priority}
                onChange={(e) => setFilters({ priority: e.target.value as typeof filters.priority })}
              >
                <option value="all">All Priorities</option>
                <option value="urgent">Urgent</option>
                <option value="high">High</option>
                <option value="medium">Medium</option>
                <option value="low">Low</option>
              </NativeSelect>

              <NativeSelect
                aria-label="Filter by project"
                value={filters.projectId}
                onChange={(e) => setFilters({ projectId: e.target.value })}
              >
                <option value="all">All Projects</option>
                {projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </NativeSelect>

              <NativeSelect
                aria-label="Sort resources"
                value={`${filters.sortBy}:${filters.sortDir}`}
                onChange={(e) => {
                  const [sortBy, sortDir] = e.target.value.split(':') as [
                    typeof filters.sortBy,
                    typeof filters.sortDir,
                  ];
                  setFilters({ sortBy, sortDir });
                }}
              >
                <option value="updatedAt:desc">Recently Updated</option>
                <option value="createdAt:desc">Newest Added</option>
                <option value="title:asc">Title (A–Z)</option>
                <option value="priority:desc">Highest Priority</option>
              </NativeSelect>

              <Button
                size="xs"
                variant={filters.favoriteOnly ? 'secondary' : 'ghost'}
                icon={<Star className={`w-3 h-3 ${filters.favoriteOnly ? 'fill-[var(--status-warning)] text-[var(--status-warning)]' : ''}`} />}
                onClick={() => setFilters({ favoriteOnly: !filters.favoriteOnly })}
              >
                Favorites
              </Button>

              <Button
                size="xs"
                variant="ghost"
                icon={<RotateCcw className="w-3 h-3" />}
                onClick={resetFilters}
              >
                Reset
              </Button>
            </div>
          </div>

          {/* Views */}
          {serverMode && page.data && <div className="flex gap-2 items-center text-xs">
            <Button disabled={!offset} onClick={() => setCursor({filter,offset:offset-40})}>Previous resources</Button>
            {page.data.total} matching resources · page {offset/40+1}
            <Button disabled={offset+40 >= page.data.total} onClick={() => setCursor({filter,offset:offset+40})}>Next resources</Button>
          </div>}
          {page.isError ? <Button onClick={() => void page.refetch()}>Retry resources</Button>
            : page.isLoading ? <p>Loading resources…</p> : filteredResources.length === 0 ? (
            <MinimalEmptyState
              title={
                snapshot.resources.filter((r) => !r.deletedAt).length === 0
                  ? 'Your resource library is empty.'
                  : 'No matching resources'
              }
              description={
                snapshot.resources.filter((r) => !r.deletedAt).length === 0
                  ? 'Save links, videos, repositories, articles, or papers to build your personal knowledge library.'
                  : 'Adjust your filters or save a new resource URL to your Knowledge Vault.'
              }
              action={
                <Button size="sm" variant="primary" onClick={() => setModalOpen(true)}>
                  Save resource
                </Button>
              }
            />
          ) : viewMode === 'list' ? (
            <div className="divide-y divide-[var(--border-subtle)]">
              {filteredResources.map((r) => (
                <ItemRow
                  key={r.id}
                  actions={
                    <div className="flex items-center gap-2 shrink-0">
                      <ResourceStatusBadge status={r.status} />
                      <PriorityBadge priority={r.priority} />
                      <button
                        type="button"
                        aria-label={`Favorite ${r.title}`}
                        onClick={() =>
                          updateResource.mutate({ id: r.id, patch: { favorite: !r.favorite } })
                        }
                        className="p-1 rounded hover:bg-[var(--bg-hover)] cursor-pointer"
                      >
                        <Star
                          className={`w-3.5 h-3.5 ${
                            r.favorite
                              ? 'fill-[var(--status-warning)] text-[var(--status-warning)]'
                              : 'text-[var(--text-muted)]'
                          }`}
                        />
                      </button>
                      <ContextualActions
                        primary={
                          <Button
                            size="xs"
                            variant="ghost"
                            onClick={() => inspectItem({ type: 'resource', id: r.id })}
                          >
                            Inspect
                          </Button>
                        }
                        menuLabel={`Actions for ${r.title}`}
                        overflow={[
                          {
                            label: 'Edit',
                            icon: <Edit2 className="w-3.5 h-3.5" />,
                            onSelect: () => {
                              setEditingResource(r);
                              setModalOpen(true);
                            },
                          },
                          {
                            label: 'Delete',
                            danger: true,
                            icon: <Trash2 className="w-3.5 h-3.5" />,
                            onSelect: () => void handleDelete(r),
                          },
                        ]}
                      />
                    </div>
                  }
                >
                  <div className="min-w-0 space-y-1">
                    <div className="flex items-center gap-2 flex-wrap">
                      <Link
                        to={`/knowledge/vault/${r.id}`}
                        className="text-[14px] font-medium text-[var(--text-primary)] hover:text-[var(--accent-primary)] truncate"
                      >
                        {r.title}
                      </Link>
                      <span className="text-[11px] font-medium text-[var(--text-muted)] capitalize">
                        {r.sourcePlatform}
                      </span>
                      {r.collectionId && colsMap.get(r.collectionId) && (
                        <span className="text-[11px] text-[var(--text-muted)]">
                          · {colsMap.get(r.collectionId)!.name}
                        </span>
                      )}
                      {r.tagIds.map((tid) => (
                        <Badge key={tid} variant="accent">
                          #{tagsMap.get(tid)?.name ?? tid}
                        </Badge>
                      ))}
                    </div>
                    <div className="flex items-center gap-3 text-xs text-[var(--text-muted)]">
                      <a
                        href={r.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 hover:text-[var(--accent-primary)] truncate max-w-[400px]"
                      >
                        {r.url} <ExternalLink className="w-3 h-3 shrink-0" />
                      </a>
                      {r.estimatedMinutes && <span className="font-mono">{r.estimatedMinutes}m</span>}
                    </div>
                  </div>
                </ItemRow>
              ))}
            </div>
          ) : viewMode === 'table' ? (
            <div className="overflow-x-auto border-t border-[var(--border-subtle)]">
              <table className="w-full text-left border-collapse text-xs">
                <thead>
                  <tr className="border-b border-[var(--border-primary)] text-[var(--text-muted)]">
                    <th className="px-3 py-2.5 font-medium">Title</th>
                    <th className="px-3 py-2.5 font-medium">Platform</th>
                    <th className="px-3 py-2.5 font-medium">Collection</th>
                    <th className="px-3 py-2.5 font-medium">Status</th>
                    <th className="px-3 py-2.5 font-medium">Priority</th>
                    <th className="px-3 py-2.5 font-medium">Updated</th>
                    <th className="px-3 py-2.5 font-medium text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border-subtle)]">
                  {filteredResources.map((r) => (
                    <tr key={r.id} className="hover:bg-[var(--bg-hover)] transition-colors">
                      <td className="px-3 py-2.5 max-w-[280px]">
                        <Link
                          to={`/knowledge/vault/${r.id}`}
                          className="font-medium text-[var(--text-primary)] hover:text-[var(--accent-primary)] block truncate"
                        >
                          {r.title}
                        </Link>
                      </td>
                      <td className="px-3 py-2.5 text-[var(--text-secondary)] capitalize">
                        {r.sourcePlatform}
                      </td>
                      <td className="px-3 py-2.5 text-[var(--text-secondary)]">
                        {r.collectionId ? (colsMap.get(r.collectionId)?.name ?? '—') : '—'}
                      </td>
                      <td className="px-3 py-2.5">
                        <ResourceStatusBadge status={r.status} />
                      </td>
                      <td className="px-3 py-2.5">
                        <PriorityBadge priority={r.priority} />
                      </td>
                      <td className="px-3 py-2.5 font-mono text-[var(--text-muted)]">
                        {formatDateKey(r.updatedAt.slice(0, 10), df)}
                      </td>
                      <td className="px-3 py-2.5 text-right space-x-1 whitespace-nowrap">
                        <Button
                          size="xs"
                          variant="ghost"
                          onClick={() => {
                            setEditingResource(r);
                            setModalOpen(true);
                          }}
                        >
                          Edit
                        </Button>
                        <Button
                          size="xs"
                          variant="ghost"
                          onClick={() => void handleDelete(r)}
                        >
                          Delete
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : viewMode === 'gallery' ? (
            <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-3">
              {filteredResources.map((r) => (
                <Card key={r.id} className="flex flex-col justify-between gap-3">
                  <div className="space-y-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <Badge>{r.sourcePlatform}</Badge>
                      <ResourceStatusBadge status={r.status} />
                    </div>
                    <Link
                      to={`/knowledge/vault/${r.id}`}
                      className="text-[14px] font-semibold text-[var(--text-primary)] hover:text-[var(--accent-primary)] block"
                    >
                      {r.title}
                    </Link>
                    <p className="text-xs text-[var(--text-secondary)] line-clamp-2">
                      {r.description || r.reasonForSaving || r.url}
                    </p>
                  </div>
                  <div className="flex items-center justify-between pt-2 border-t border-[var(--border-subtle)] text-xs">
                    <PriorityBadge priority={r.priority} />
                    <a
                      href={r.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 text-[var(--accent-primary)] hover:underline"
                    >
                      Open <ExternalLink className="w-3 h-3" />
                    </a>
                  </div>
                </Card>
              ))}
            </div>
          ) : (
            <div className="flex gap-3 overflow-x-auto pb-2">
              {KANBAN_STATUSES.map((col) => {
                const items = filteredResources.filter((r) => r.status === col.status);
                return (
                  <div
                    key={col.status}
                    className="w-[260px] shrink-0 rounded-[8px] border border-[var(--border-primary)] bg-[var(--bg-subtle)] p-2.5 space-y-2"
                  >
                    <div className="flex items-center justify-between text-xs font-semibold text-[var(--text-primary)]">
                      <span>{col.label}</span>
                      <span className="font-mono text-[var(--text-muted)]">{items.length}</span>
                    </div>
                    <div className="space-y-2">
                      {items.map((r) => (
                        <Card key={r.id} padding="sm" className="space-y-2">
                          <Link
                            to={`/knowledge/vault/${r.id}`}
                            className="text-xs font-medium text-[var(--text-primary)] hover:text-[var(--accent-primary)] block"
                          >
                            {r.title}
                          </Link>
                          <div className="flex items-center justify-between gap-1">
                            <PriorityBadge priority={r.priority} />
                            <NativeSelect
                              aria-label={`Change status for ${r.title}`}
                              value={r.status}
                              onChange={(e) =>
                                updateResource.mutate({
                                  id: r.id,
                                  patch: { status: e.target.value as ResourceStatus },
                                })
                              }
                            >
                              {KANBAN_STATUSES.map((s) => (
                                <option key={s.status} value={s.status}>
                                  {s.label}
                                </option>
                              ))}
                            </NativeSelect>
                          </div>
                        </Card>
                      ))}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </SpatialSurface>
      </div>

      <ResourceModal
        open={modalOpen}
        onOpenChange={setModalOpen}
        editing={editingResource}
      />
    </div>
  );
}
