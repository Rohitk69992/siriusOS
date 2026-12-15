import { useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  ArrowLeft,
  ArrowRight,
  Copy,
  Kanban,
  LayoutGrid,
  Plus,
  Settings2,
  Table as TableIcon,
  Trash2,
} from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { ConfirmDialog, Dialog } from '@/components/ui/Dialog';
import { Input, NativeSelect } from '@/components/ui/Input';
import { Checkbox } from '@/components/ui/Primitives';
import { SpatialSurface } from '@/components/ui/SpatialSurface';
import { MinimalEmptyState, PageHeader } from '@/components/ui/WorkspacePrimitives';
import { useWorkspaceMutation, useWorkspaceSnapshot } from '@/hooks/useWorkspaceData';
import { useQuery } from '@tanstack/react-query';
import { databaseOutlines, databasePage, updateDatabasePage } from '@/services/serverWorkspace';
import { request } from '@/services/workspaceApi';
import { serverMode, workspaceService } from '@/services/workspace';
import { useUIStore } from '@/stores/useUIStore';
import type {
  CustomDatabase,
  DatabaseCellValue,
  DatabaseProperty,
  DatabasePropertyType,
  DatabaseRecord,
} from '@/types/domain';
import { generateId } from '@/utils/uuid';
import { DATABASE_TEMPLATES } from './DatabaseTemplates';

export function DatabasesPage() {
  const [searchParams] = useSearchParams();
  const { data: snapshot } = useWorkspaceSnapshot();
  const pushToast = useUIStore((s) => s.pushToast);

  const [selectedDbId, setSelectedDbId] = useState<string>('');
  const [viewType, setViewType] = useState<'table' | 'gallery' | 'board'>('table');
  const [search, setSearch] = useState('');
  const [sortPropId, setSortPropId] = useState<string>('');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('asc');

  const [createModalOpen, setCreateModalOpen] = useState(false);
  const [newDbName, setNewDbName] = useState('');
  const [selectedTemplateKey, setSelectedTemplateKey] = useState<string>('blank');

  const [schemaModalOpen, setSchemaModalOpen] = useState(false);
  const [newPropName, setNewPropName] = useState('');
  const [newPropType, setNewPropType] = useState<DatabasePropertyType>('text');
  const [newPropOptions, setNewPropOptions] = useState('Option A, Option B, Option C');
  const [pendingDestructiveProp, setPendingDestructiveProp] = useState<DatabaseProperty | null>(null);

  const createDb = useWorkspaceMutation((p: Parameters<typeof workspaceService.createDatabase>[0]) =>
    workspaceService.createDatabase(p),
  );
  const outlines = useQuery({
    queryKey:['server','databases'], enabled:serverMode, retry:false, gcTime:0,
    queryFn:({signal}) => databaseOutlines(signal),
  });
  const [offset,setOffset] = useState(0);
  const [noteFilter,setNoteFilter] = useState('');
  const deleteDb = useWorkspaceMutation((id: string) =>
    workspaceService.softDeleteDatabase(id),
  );

  const activeDbs = useMemo(
    () => serverMode ? outlines.data ?? [] : (snapshot?.databases ?? []).filter((d) => !d.deletedAt && !d.archivedAt),
    [snapshot?.databases, outlines.data],
  );

  useEffect(() => {
    const paramDb = searchParams.get('db');
    if (paramDb && activeDbs.some((d) => d.id === paramDb)) {
      setSelectedDbId(paramDb);
    } else if (!selectedDbId && activeDbs.length > 0) {
      setSelectedDbId(activeDbs[0].id);
    }
  }, [searchParams, activeDbs, selectedDbId]);

  const selected = activeDbs.find(d => d.id === selectedDbId) ?? activeDbs[0];
  const query = new URLSearchParams({search, sortDir, limit:'40', offset:String(offset)});
  if (sortPropId) query.set('sortBy',sortPropId);
  const page = useQuery({
    queryKey:['server','records',selected?.id,query.toString()], enabled:serverMode && !!selected,
    retry:false, gcTime:0, queryFn:({signal}) => databasePage(selected,query.toString(),signal),
  });
  const activeDb = serverMode && selected ? {...selected,records:page.data?.items ?? []} : selected;
  const [resourceFilter,setResourceFilter] = useState('');
  const hasResourceLinks = activeDb?.properties.some(p => p.type === 'relation' && p.relationTarget === 'resources');
  const resourceChoices = useQuery({
    queryKey:['server','relation-resources',resourceFilter],enabled:serverMode && !!hasResourceLinks,retry:false,gcTime:0,
    queryFn:({signal}) => request<{items:{id:string;title:string}[]}>(
      'resources?includeArchived=true&limit=100&search=' + encodeURIComponent(resourceFilter),{signal}),
  });
  const hasNoteLinks = activeDb?.properties.some(p => p.relationTarget === 'notes');
  const choices = useQuery({
    queryKey:['server','relation-notes',noteFilter], enabled:serverMode && !!hasNoteLinks, retry:false, gcTime:0,
    queryFn:({signal}) => request<{items:{id:string;title:string}[]}>(
      'notes?includeArchived=true&limit=100&search=' + encodeURIComponent(noteFilter),{signal}),
  });
  const updateDb = useWorkspaceMutation(async ({id,patch}:{id:string;patch:Partial<CustomDatabase>}) => {
    if (!serverMode) return workspaceService.updateDatabase(id,patch);
    if (!activeDb || activeDb.id !== id || !page.data) throw new Error('Reload this page before editing.');
    return updateDatabasePage(activeDb,patch);
  });

  const filteredRecords = useMemo(() => {
    if (!activeDb) return [];
    if (serverMode) return activeDb.records;
    const q = search.trim().toLowerCase();
    const list = activeDb.records.filter((rec) => {
      if (!q) return true;
      return Object.values(rec.values).some((v) => String(v ?? '').toLowerCase().includes(q));
    });
    if (sortPropId) {
      list.sort((a, b) => {
        const va = String(a.values[sortPropId] ?? '');
        const vb = String(b.values[sortPropId] ?? '');
        const cmp = va.localeCompare(vb, undefined, { numeric: true });
        return sortDir === 'asc' ? cmp : -cmp;
      });
    }
    return list;
  }, [activeDb, search, sortPropId, sortDir]);

  if (!snapshot) return null;

  const handleCreateDb = async (e: React.FormEvent) => {
    e.preventDefault();
    let payload: Omit<CustomDatabase, 'id' | 'createdAt' | 'updatedAt'>;
    if (selectedTemplateKey !== 'blank') {
      const tpl = DATABASE_TEMPLATES.find((t) => t.key === selectedTemplateKey)!;
      const built = tpl.build();
      payload = {
        ...built,
        name: newDbName.trim() || built.name,
      };
    } else {
      payload = {
        name: newDbName.trim() || 'Untitled Database',
        description: 'Custom structured collection',
        icon: 'Table2',
        favorite: false,
        properties: [
          { id: 'col-name', name: 'Name', type: 'text' },
          { id: 'col-status', name: 'Status', type: 'status', options: ['Draft', 'Active', 'Done'] },
          { id: 'col-date', name: 'Date', type: 'date' },
        ],
        records: [],
        views: [{ id: 'v-default', name: 'Table', type: 'table' }],
      };
    }
    const created = await createDb.mutateAsync(payload);
    setSelectedDbId(created.id);
    setNewDbName('');
    setCreateModalOpen(false);
    pushToast({ title: `Created database "${created.name}"`, variant: 'success' });
  };

  const addRecord = () => {
    if (!activeDb) return;
    const now = new Date().toISOString();
    const initialValues: Record<string, DatabaseCellValue> = {};
    for (const p of activeDb.properties) {
      if (p.type === 'checkbox') initialValues[p.id] = false;
      else if (p.type === 'multi_select') initialValues[p.id] = [];
      else if (p.type === 'status' || p.type === 'select') initialValues[p.id] = p.options?.[0] ?? '';
      else initialValues[p.id] = '';
    }
    const newRec: DatabaseRecord = {
      id: generateId(),
      values: initialValues,
      createdAt: now,
      updatedAt: now,
    };
    updateDb.mutate({
      id: activeDb.id,
      patch: { records: [newRec, ...activeDb.records] },
    });
  };

  const updateCell = (recordId: string, propId: string, val: DatabaseCellValue) => {
    if (!activeDb) return;
    const now = new Date().toISOString();
    updateDb.mutate({
      id: activeDb.id,
      patch: {
        records: activeDb.records.map((r) =>
          r.id === recordId ? { ...r, values: { ...r.values, [propId]: val }, updatedAt: now } : r,
        ),
      },
    });
  };

  const duplicateRecord = (rec: DatabaseRecord) => {
    if (!activeDb) return;
    const now = new Date().toISOString();
    updateDb.mutate({
      id: activeDb.id,
      patch: {
        records: [
          { id: generateId(), values: { ...rec.values }, createdAt: now, updatedAt: now },
          ...activeDb.records,
        ],
      },
    });
  };

  const deleteRecord = (recordId: string) => {
    if (!activeDb) return;
    updateDb.mutate({
      id: activeDb.id,
      patch: { records: activeDb.records.filter((r) => r.id !== recordId) },
    });
  };

  const moveProperty = (index: number, delta: -1 | 1) => {
    if (!activeDb) return;
    const target = index + delta;
    if (target < 0 || target >= activeDb.properties.length) return;
    const nextProps = [...activeDb.properties];
    const [moved] = nextProps.splice(index, 1);
    nextProps.splice(target, 0, moved);
    updateDb.mutate({ id: activeDb.id, patch: { properties: nextProps } });
  };

  const renderCellInput = (rec: DatabaseRecord, prop: DatabaseProperty) => {
    const val = rec.values[prop.id];
    if (prop.type === 'checkbox') {
      return (
        <Checkbox
          checked={Boolean(val)}
          onCheckedChange={(checked) => updateCell(rec.id, prop.id, checked)}
          ariaLabel={`${prop.name} checkbox`}
        />
      );
    }
    if (prop.type === 'select' || prop.type === 'status') {
      const opts = prop.options ?? [];
      return (
        <select
          value={String(val ?? '')}
          onChange={(e) => updateCell(rec.id, prop.id, e.target.value)}
          className="h-7 rounded border border-[var(--border-primary)] bg-[var(--bg-app)] px-1.5 text-xs text-[var(--text-primary)]"
        >
          <option value="">—</option>
          {opts.map((o) => (
            <option key={o} value={o}>
              {o}
            </option>
          ))}
        </select>
      );
    }
    if (prop.type === 'multi_select') {
      const current = Array.isArray(val) ? val : [];
      return (
        <div className="flex flex-wrap gap-1">
          {(prop.options ?? []).map((opt) => {
            const active = current.includes(opt);
            return (
              <button
                key={opt}
                type="button"
                onClick={() =>
                  updateCell(
                    rec.id,
                    prop.id,
                    active ? current.filter((x) => x !== opt) : [...current, opt],
                  )
                }
                className={`rounded px-1.5 py-0.5 text-[10.5px] border cursor-pointer ${
                  active
                    ? 'bg-[var(--accent-soft)] border-[var(--accent-border)] text-[var(--accent-primary)]'
                    : 'border-[var(--border-primary)] text-[var(--text-muted)]'
                }`}
              >
                {opt}
              </button>
            );
          })}
        </div>
      );
    }
    if (prop.type === 'relation') {
      const items =
        prop.relationTarget === 'projects'
          ? snapshot.projects.map((p) => ({ id: p.id, label: p.name }))
          : prop.relationTarget === 'notes'
            ? (serverMode ? choices.data?.items ?? [] : snapshot.notes).map((n) => ({ id: n.id, label: n.title }))
            : (serverMode ? resourceChoices.data?.items ?? [] : snapshot.resources).map((r) => ({ id: r.id, label: r.title }));
      return (
        <select
          value={String(val ?? '')}
          onChange={(e) => updateCell(rec.id, prop.id, e.target.value)}
          className="h-7 rounded border border-[var(--border-primary)] bg-[var(--bg-app)] px-1.5 text-xs text-[var(--text-primary)] max-w-[160px]"
        >
          <option value="">Unlinked</option>
          {val && !items.some(item => item.id === val) && <option value={String(val)}>Current link</option>}
          {items.map((it) => (
            <option key={it.id} value={it.id}>
              {it.label}
            </option>
          ))}
        </select>
      );
    }
    if (prop.type === 'file') {
      return (
        <select
          value={String(val ?? '')}
          onChange={(e) => updateCell(rec.id, prop.id, e.target.value)}
          className="h-7 rounded border border-[var(--border-primary)] bg-[var(--bg-app)] px-1.5 text-xs text-[var(--text-primary)] max-w-[160px]"
        >
          <option value="">No file</option>
          {snapshot.attachments
            .filter((a) => !a.deletedAt)
            .map((a) => (
              <option key={a.id} value={a.id}>
                {a.name}
              </option>
            ))}
        </select>
      );
    }

    return (
      <input
        type={prop.type === 'number' ? 'number' : prop.type === 'date' ? 'date' : 'text'}
        value={String(val ?? '')}
        onChange={(e) =>
          updateCell(
            rec.id,
            prop.id,
            prop.type === 'number' ? (e.target.value ? Number(e.target.value) : '') : e.target.value,
          )
        }
        placeholder="—"
        className="w-full min-w-[110px] rounded px-1.5 py-1 text-xs bg-transparent hover:bg-[var(--bg-app)] focus:bg-[var(--bg-app)] border border-transparent focus:border-[var(--accent-primary)] focus:outline-none text-[var(--text-primary)]"
      />
    );
  };

  const boardGroupProp = activeDb?.properties.find(
    (p) => p.type === 'status' || p.type === 'select',
  );

  return (
    <div className="space-y-6">
      <PageHeader
        title="Custom Databases"
        actions={
          <Button
            size="sm"
            variant="primary"
            icon={<Plus className="w-3.5 h-3.5" />}
            onClick={() => setCreateModalOpen(true)}
          >
            New Database
          </Button>
        }
      />

      {serverMode && outlines.isError && <button onClick={() => void outlines.refetch()}>Retry databases</button>}
      {/* Spatial Database Switcher Tabs */}
      {activeDbs.length > 0 && (
        <SpatialSurface level="panel" className="p-2 flex flex-wrap items-center gap-1.5">
          {activeDbs.map((db) => (
            <button
              key={db.id}
              type="button"
              onClick={() => { setSelectedDbId(db.id); setOffset(0); setSortPropId(''); setSearch(''); }}
              className={`rounded-[var(--radius-md)] px-3 py-1.5 text-xs font-medium cursor-pointer transition-all ${
                activeDb?.id === db.id
                  ? 'bg-[var(--bg-active)] text-[var(--text-primary)] shadow-[var(--shadow-sm)] border border-[var(--border-focus)]/40'
                  : 'text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] border border-transparent'
              }`}
            >
              {db.name}{' '}
              <span className="font-mono text-[11px] tabular-nums text-[var(--text-muted)]">
                ({(db as CustomDatabase & {recordCount?:number}).recordCount ?? db.records.length})
              </span>
            </button>
          ))}
        </SpatialSurface>
      )}

      {!activeDb ? (
        <SpatialSurface level="workspace" className="p-6">
          <MinimalEmptyState
            title="No databases created yet"
            description="Start from a blank schema or choose a template like Coding Problems, Research Papers, or Internship Applications."
            action={
              <Button size="sm" variant="primary" onClick={() => setCreateModalOpen(true)}>
                Create Database
              </Button>
            }
          />
        </SpatialSurface>
      ) : (
        <div className="space-y-4">
          {/* Active DB Spatial Controls & Pagination */}
          <SpatialSurface level="panel" className="p-4 space-y-3">
            {serverMode && (
              <div className="flex flex-wrap gap-2 items-center text-xs pb-2 border-b border-[var(--border-subtle)]">
                <Button disabled={!offset} size="xs" variant="secondary" onClick={() => setOffset(offset-40)}>Previous records</Button>
                {page.isError ? <button onClick={() => void page.refetch()} className="text-[var(--status-error)] hover:underline">Retry records</button>
                  : page.data ? <span className="font-mono tabular-nums text-[var(--text-muted)]">{page.data.total} matching records · page {offset/40+1}</span> : 'Loading records…'}
                <Button disabled={!page.data || offset+40 >= page.data.total} size="xs" variant="secondary" onClick={() => setOffset(offset+40)}>Next records</Button>
                {hasResourceLinks && <Input aria-label="Filter resource links" placeholder="Find a resource to link" maxLength={200}
                  value={resourceFilter} onChange={e => setResourceFilter(e.target.value)} />}
                {hasNoteLinks && <Input aria-label="Filter note links" placeholder="Find a note to link" maxLength={200}
                  value={noteFilter} onChange={e => setNoteFilter(e.target.value)} />}
              </div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2 flex-1">
                <div className="w-56">
                  <Input
                    placeholder={`Search ${activeDb.name}…`}
                    value={search}
                    maxLength={200} onChange={(e) => {setOffset(0); setSearch(e.target.value);}}
                  />
                </div>
                <NativeSelect
                  aria-label="Sort database records"
                  value={sortPropId}
                  onChange={(e) => setSortPropId(e.target.value)}
                >
                  <option value="">Default order</option>
                  {activeDb.properties.map((p) => (
                    <option key={p.id} value={p.id}>
                      Sort: {p.name}
                    </option>
                  ))}
                </NativeSelect>
                {sortPropId && (
                  <Button
                    size="xs"
                    variant="ghost"
                    onClick={() => setSortDir((d) => (d === 'asc' ? 'desc' : 'asc'))}
                  >
                    {sortDir.toUpperCase()}
                  </Button>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-1.5">
                <div className="flex items-center rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-0.5">
                  <button
                    type="button"
                    onClick={() => setViewType('table')}
                    className={`inline-flex items-center gap-1 rounded-[var(--radius-sm)] px-2.5 py-1 text-xs cursor-pointer transition-colors ${
                      viewType === 'table'
                        ? 'bg-[var(--bg-active)] text-[var(--text-primary)] font-medium'
                        : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                    }`}
                  >
                    <TableIcon className="w-3.5 h-3.5" /> Table
                  </button>
                  <button
                    type="button"
                    onClick={() => setViewType('gallery')}
                    className={`inline-flex items-center gap-1 rounded-[var(--radius-sm)] px-2.5 py-1 text-xs cursor-pointer transition-colors ${
                      viewType === 'gallery'
                        ? 'bg-[var(--bg-active)] text-[var(--text-primary)] font-medium'
                        : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                    }`}
                  >
                    <LayoutGrid className="w-3.5 h-3.5" /> Gallery
                  </button>
                  <button
                    type="button"
                    onClick={() => setViewType('board')}
                    className={`inline-flex items-center gap-1 rounded-[var(--radius-sm)] px-2.5 py-1 text-xs cursor-pointer transition-colors ${
                      viewType === 'board'
                        ? 'bg-[var(--bg-active)] text-[var(--text-primary)] font-medium'
                        : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                    }`}
                  >
                    <Kanban className="w-3.5 h-3.5" /> Board
                  </button>
                </div>

                <Button
                  size="xs"
                  variant="ghost"
                  icon={<Settings2 className="w-3.5 h-3.5" />}
                  onClick={() => setSchemaModalOpen(true)}
                >
                  Properties
                </Button>
                <Button
                  size="xs"
                  variant="primary"
                  icon={<Plus className="w-3.5 h-3.5" />}
                  onClick={addRecord}
                >
                  Add Record
                </Button>
              </div>
            </div>
          </SpatialSurface>

          {viewType === 'table' ? (
            <SpatialSurface level="workspace" className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-xs">
                <thead className="sticky top-0 z-10 bg-[var(--bg-elevated)]/95 backdrop-blur-sm">
                  <tr className="border-b border-[var(--border-primary)] text-[var(--text-muted)]">
                    {activeDb.properties.map((prop) => (
                      <th key={prop.id} className="px-3.5 py-2.5 font-medium whitespace-nowrap">
                        {prop.name}{' '}
                        <span className="font-mono text-[10px] opacity-70">({prop.type})</span>
                      </th>
                    ))}
                    <th className="px-3.5 py-2.5 text-right font-medium">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border-subtle)]">
                  {filteredRecords.map((rec) => (
                    <tr key={rec.id} className="hover:bg-[var(--bg-hover)] transition-colors">
                      {activeDb.properties.map((prop) => (
                        <td key={prop.id} className="px-3 py-2 align-middle">
                          {renderCellInput(rec, prop)}
                        </td>
                      ))}
                      <td className="px-3 py-2 text-right whitespace-nowrap space-x-1">
                        <Button
                          size="xs"
                          variant="ghost"
                          aria-label="Duplicate record"
                          icon={<Copy className="w-3.5 h-3.5" />}
                          onClick={() => duplicateRecord(rec)}
                        />
                        <Button
                          size="xs"
                          variant="ghost"
                          aria-label="Delete record"
                          icon={<Trash2 className="w-3.5 h-3.5 text-[var(--status-error)]" />}
                          onClick={() => deleteRecord(rec.id)}
                        />
                      </td>
                    </tr>
                  ))}
                  {filteredRecords.length === 0 && (
                    <tr>
                      <td
                        colSpan={activeDb.properties.length + 1}
                        className="px-4 py-10 text-center text-[var(--text-muted)]"
                      >
                        No records in this database yet. Click &ldquo;Add Record&rdquo; above.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </SpatialSurface>
          ) : viewType === 'gallery' ? (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
              {filteredRecords.map((rec) => {
                const titleProp = activeDb.properties[0];
                return (
                  <Card key={rec.id} className="space-y-2">
                    <div className="font-semibold text-sm text-[var(--text-primary)]">
                      {String(rec.values[titleProp?.id] || 'Untitled record')}
                    </div>
                    <div className="space-y-1 text-xs">
                      {activeDb.properties.slice(1, 5).map((p) => (
                        <div key={p.id} className="flex items-center justify-between gap-2">
                          <span className="text-[var(--text-muted)]">{p.name}:</span>
                          <span className="text-[var(--text-secondary)] truncate">
                            {Array.isArray(rec.values[p.id])
                              ? (rec.values[p.id] as string[]).join(', ')
                              : String(rec.values[p.id] ?? '—')}
                          </span>
                        </div>
                      ))}
                    </div>
                  </Card>
                );
              })}
            </div>
          ) : !boardGroupProp ? (
            <p className="text-xs text-[var(--text-secondary)] py-4">
              Board view requires at least one <Badge>status</Badge> or <Badge>select</Badge> property.
            </p>
          ) : (
            <div className="flex gap-3 overflow-x-auto pb-2">
              {(boardGroupProp.options ?? ['Unassigned']).map((opt) => {
                const colRecords = filteredRecords.filter(
                  (r) => String(r.values[boardGroupProp.id] ?? '') === opt,
                );
                const titleProp = activeDb.properties[0];
                return (
                  <div
                    key={opt}
                    className="w-[268px] shrink-0 rounded-[var(--radius-lg)] border border-[var(--border-subtle)] bg-[var(--bg-elevated)]/90 p-3 space-y-2.5"
                  >
                    <div className="flex items-center justify-between text-xs font-semibold">
                      <span className="text-[var(--text-primary)]">{opt}</span>
                      <span className="font-mono text-[var(--text-muted)] tabular-nums">{colRecords.length}</span>
                    </div>
                    {colRecords.map((rec) => (
                      <Card key={rec.id} padding="sm" className="space-y-2">
                        <div className="text-xs font-medium text-[var(--text-primary)]">
                          {String(rec.values[titleProp?.id] || 'Untitled')}
                        </div>
                        <select
                          value={String(rec.values[boardGroupProp.id] ?? '')}
                          onChange={(e) => updateCell(rec.id, boardGroupProp.id, e.target.value)}
                          className="h-7 w-full rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 text-xs text-[var(--text-secondary)]"
                        >
                          {(boardGroupProp.options ?? []).map((o) => (
                            <option key={o} value={o}>
                              {o}
                            </option>
                          ))}
                        </select>
                      </Card>
                    ))}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* Create Database Modal */}
      <Dialog
        open={createModalOpen}
        onOpenChange={setCreateModalOpen}
        title="Create Custom Database"
        maxWidth="md"
      >
        <form onSubmit={handleCreateDb} className="space-y-3">
          <Input
            label="Database Name"
            placeholder="Optional when using a template..."
            value={newDbName}
            onChange={(e) => setNewDbName(e.target.value)}
          />
          <NativeSelect
            label="Start From Template"
            value={selectedTemplateKey}
            onChange={(e) => setSelectedTemplateKey(e.target.value)}
          >
            <option value="blank">Blank Database</option>
            {DATABASE_TEMPLATES.map((tpl) => (
              <option key={tpl.key} value={tpl.key}>
                {tpl.name} — {tpl.description}
              </option>
            ))}
          </NativeSelect>
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="ghost" onClick={() => setCreateModalOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary">
              Create Database
            </Button>
          </div>
        </form>
      </Dialog>

      {/* Schema / Properties Editor Modal */}
      {activeDb && (
        <Dialog
          open={schemaModalOpen}
          onOpenChange={setSchemaModalOpen}
          title={`Schema Properties — ${activeDb.name}`}
          description="Reorder columns, add new fields, or remove properties."
          maxWidth="md"
        >
          <div className="space-y-4">
            <div className="space-y-1.5">
              {activeDb.properties.map((prop, idx) => (
                <div
                  key={prop.id}
                  className="flex items-center justify-between gap-2 rounded-[6px] border border-[var(--border-primary)] bg-[var(--bg-subtle)] px-2.5 py-1.5 text-xs"
                >
                  <div>
                    <span className="font-medium text-[var(--text-primary)]">{prop.name}</span>{' '}
                    <Badge>{prop.type}</Badge>
                  </div>
                  <div className="flex items-center gap-1">
                    <Button
                      size="xs"
                      variant="ghost"
                      disabled={idx === 0}
                      onClick={() => moveProperty(idx, -1)}
                      icon={<ArrowLeft className="w-3 h-3" />}
                    />
                    <Button
                      size="xs"
                      variant="ghost"
                      disabled={idx === activeDb.properties.length - 1}
                      onClick={() => moveProperty(idx, 1)}
                      icon={<ArrowRight className="w-3 h-3" />}
                    />
                    <Button
                      size="xs"
                      variant="ghost"
                      disabled={activeDb.properties.length <= 1}
                      icon={<Trash2 className="w-3 h-3 text-[var(--status-error)]" />}
                      onClick={() => setPendingDestructiveProp(prop)}
                    />
                  </div>
                </div>
              ))}
            </div>

            <div className="border-t border-[var(--border-subtle)] pt-3 space-y-2.5">
              <div className="text-xs font-semibold">Add New Property</div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                <Input
                  label="Column Name"
                  value={newPropName}
                  onChange={(e) => setNewPropName(e.target.value)}
                  placeholder="e.g., Difficulty"
                />
                <NativeSelect
                  label="Property Type"
                  value={newPropType}
                  onChange={(e) => setNewPropType(e.target.value as DatabasePropertyType)}
                >
                  <option value="text">Text</option>
                  <option value="long_text">Long Text</option>
                  <option value="number">Number</option>
                  <option value="date">Date</option>
                  <option value="checkbox">Checkbox</option>
                  <option value="select">Single Select</option>
                  <option value="multi_select">Multi Select</option>
                  <option value="url">URL</option>
                  <option value="status">Status</option>
                  <option value="relation">Relation</option>
                  <option value="file">File Reference</option>
                </NativeSelect>
              </div>
              {(newPropType === 'select' ||
                newPropType === 'multi_select' ||
                newPropType === 'status') && (
                <Input
                  label="Options (comma separated)"
                  value={newPropOptions}
                  onChange={(e) => setNewPropOptions(e.target.value)}
                />
              )}
              <Button
                size="sm"
                variant="secondary"
                disabled={!newPropName.trim()}
                onClick={() => {
                  const newProp: DatabaseProperty = {
                    id: `prop-${generateId().slice(0, 8)}`,
                    name: newPropName.trim(),
                    type: newPropType,
                    options:
                      newPropType === 'select' ||
                      newPropType === 'multi_select' ||
                      newPropType === 'status'
                        ? newPropOptions
                            .split(',')
                            .map((s) => s.trim())
                            .filter(Boolean)
                        : undefined,
                    relationTarget: newPropType === 'relation' ? 'resources' : undefined,
                  };
                  updateDb.mutate({
                    id: activeDb.id,
                    patch: { properties: [...activeDb.properties, newProp] },
                  });
                  setNewPropName('');
                }}
              >
                Add Column
              </Button>
            </div>

            <div className="flex justify-between pt-2 border-t border-[var(--border-subtle)]">
              <Button
                size="xs"
                variant="danger"
                onClick={async () => {
                  await deleteDb.mutateAsync(activeDb.id);
                  setSchemaModalOpen(false);
                  setSelectedDbId('');
                }}
              >
                Delete Database
              </Button>
              <Button size="sm" variant="primary" onClick={() => setSchemaModalOpen(false)}>
                Done
              </Button>
            </div>
          </div>
        </Dialog>
      )}

      {/* Destructive property removal warning */}
      <ConfirmDialog
        open={Boolean(pendingDestructiveProp)}
        onOpenChange={(val) => !val && setPendingDestructiveProp(null)}
        title={`Remove property "${pendingDestructiveProp?.name}"?`}
        description="Removing this column will permanently discard all values stored in this property across existing records."
        confirmLabel="Remove Property"
        onConfirm={() => {
          if (!activeDb || !pendingDestructiveProp) return;
          const propId = pendingDestructiveProp.id;
          updateDb.mutate({
            id: activeDb.id,
            patch: {
              properties: activeDb.properties.filter((p) => p.id !== propId),
              records: activeDb.records.map((r) => {
                const copy = { ...r.values };
                delete copy[propId];
                return { ...r, values: copy };
              }),
            },
          });
          setPendingDestructiveProp(null);
        }}
      />
    </div>
  );
}
