import { useState } from 'react';
import { Folder, FolderPlus, Star, Trash2, Edit2 } from 'lucide-react';
import { Button } from '@/components/ui/Button';
import { Dialog } from '@/components/ui/Dialog';
import { Input, NativeSelect, Textarea } from '@/components/ui/Input';
import { useWorkspaceMutation, useWorkspaceSnapshot } from '@/hooks/useWorkspaceData';
import { workspaceService } from '@/services/workspace';
import { useUIStore } from '@/stores/useUIStore';
import type { Collection } from '@/types/domain';

export function CollectionsManager({
  selectedCollectionId,
  onSelectCollection,
}: {
  selectedCollectionId: string | 'all' | 'unassigned';
  onSelectCollection: (id: string | 'all' | 'unassigned') => void;
}) {
  const { data: snapshot } = useWorkspaceSnapshot();
  const pushToast = useUIStore((s) => s.pushToast);

  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<Collection | null>(null);
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [parentId, setParentId] = useState<string>('');
  const [error, setError] = useState<string | null>(null);

  const createCol = useWorkspaceMutation(async (p: Parameters<typeof workspaceService.createCollection>[0]) => {
    const created = await workspaceService.createCollection(p);
    setModalOpen(false);
    return created;
  });
  const updateCol = useWorkspaceMutation(
    async ({ id, patch }: { id: string; patch: Parameters<typeof workspaceService.updateCollection>[1] }) => {
      const updated = await workspaceService.updateCollection(id, patch);
      setModalOpen(false);
      return updated;
    },
  );
  const deleteCol = useWorkspaceMutation((id: string) =>
    workspaceService.softDeleteCollection(id),
  );

  if (!snapshot) return null;

  const activeCollections = snapshot.collections
    .filter((c) => !c.deletedAt && !c.archivedAt)
    .sort((a, b) => a.sortOrder - b.sortOrder || a.name.localeCompare(b.name));

  const activeResources = snapshot.resources.filter((r) => !r.deletedAt && !r.archivedAt);
  const sizes = (snapshot as {collectionSizes?: Record<string,number>}).collectionSizes;
  const countByCol = new Map<string, number>(Object.entries(sizes ?? {}));
  if (!sizes) for (const r of activeResources) {
    if (r.collectionId) {
      countByCol.set(r.collectionId, (countByCol.get(r.collectionId) ?? 0) + 1);
    }
  }

  const openNew = () => {
    setEditing(null);
    setName('');
    setDescription('');
    setParentId('');
    setError(null);
    setModalOpen(true);
  };

  const openEdit = (col: Collection) => {
    setEditing(col);
    setName(col.name);
    setDescription(col.description);
    setParentId(col.parentId ?? '');
    setError(null);
    setModalOpen(true);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) {
      setError('Collection name is required.');
      return;
    }
    try {
      if (editing) {
        await updateCol.mutateAsync({
          id: editing.id,
          patch: {
            name: name.trim(),
            description: description.trim(),
            parentId: parentId || null,
          },
        });
        pushToast({ title: 'Collection updated', variant: 'success' });
      } else {
        await createCol.mutateAsync({
          name: name.trim(),
          description: description.trim(),
          icon: 'Folder',
          parentId: parentId || null,
          favorite: false,
          sortOrder: activeCollections.length,
        });
        pushToast({ title: 'Collection created', variant: 'success' });
      }
      setModalOpen(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to save collection.');
    }
  };

  const renderTree = (parent: string | null, depth = 0) => {
    const children = activeCollections.filter((c) => c.parentId === parent);
    if (children.length === 0) return null;
    return children.map((col) => (
      <div key={col.id}>
        <div
          className={`group flex items-center justify-between gap-1 rounded-[6px] px-2 py-1.5 text-xs transition-colors ${
            selectedCollectionId === col.id
              ? 'bg-[var(--bg-active)] text-[var(--text-primary)] font-medium'
              : 'text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]'
          }`}
          style={{ paddingLeft: `${8 + depth * 14}px` }}
        >
          <button
            type="button"
            onClick={() => onSelectCollection(col.id)}
            className="flex items-center gap-1.5 min-w-0 flex-1 text-left cursor-pointer"
          >
            <Folder className="w-3.5 h-3.5 shrink-0 text-[var(--accent-primary)]" />
            <span className="truncate">{col.name}</span>
          </button>
          <div className="flex items-center gap-0.5 shrink-0">
            <span className="font-mono text-[10.5px] text-[var(--text-muted)] mr-1">
              {countByCol.get(col.id) ?? 0}
            </span>
            <button
              type="button"
              aria-label={`Favorite collection ${col.name}`}
              onClick={() =>
                updateCol.mutate({ id: col.id, patch: { favorite: !col.favorite } })
              }
              className="opacity-70 group-hover:opacity-100 p-0.5 hover:text-[var(--status-warning)] cursor-pointer"
            >
              <Star
                className={`w-3 h-3 ${
                  col.favorite ? 'fill-[var(--status-warning)] text-[var(--status-warning)]' : ''
                }`}
              />
            </button>
            <button
              type="button"
              aria-label={`Edit collection ${col.name}`}
              onClick={() => openEdit(col)}
              className="opacity-0 group-hover:opacity-100 p-0.5 hover:text-[var(--text-primary)] cursor-pointer"
            >
              <Edit2 className="w-3 h-3" />
            </button>
            <button
              type="button"
              aria-label={`Delete collection ${col.name}`}
              onClick={() => deleteCol.mutate(col.id)}
              className="opacity-0 group-hover:opacity-100 p-0.5 hover:text-[var(--status-error)] cursor-pointer"
            >
              <Trash2 className="w-3 h-3" />
            </button>
          </div>
        </div>
        {renderTree(col.id, depth + 1)}
      </div>
    ));
  };

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between px-1">
        <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
          Collections
        </span>
        <Button
          size="xs"
          variant="ghost"
          icon={<FolderPlus className="w-3.5 h-3.5" />}
          onClick={openNew}
          aria-label="New collection"
        >
          New
        </Button>
      </div>

      <div className="space-y-0.5">
        <button
          type="button"
          onClick={() => onSelectCollection('all')}
          className={`flex w-full items-center justify-between rounded-[6px] px-2 py-1.5 text-xs cursor-pointer ${
            selectedCollectionId === 'all'
              ? 'bg-[var(--bg-active)] text-[var(--text-primary)] font-medium'
              : 'text-[var(--text-secondary)] hover:bg-[var(--bg-hover)]'
          }`}
        >
          <span>All Resources</span>
          <span className="font-mono text-[10.5px] text-[var(--text-muted)]">
            {sizes ? Object.values(sizes).reduce((a,b) => a+b,0) : activeResources.length}
          </span>
        </button>

        <button
          type="button"
          onClick={() => onSelectCollection('unassigned')}
          className={`flex w-full items-center justify-between rounded-[6px] px-2 py-1.5 text-xs cursor-pointer ${
            selectedCollectionId === 'unassigned'
              ? 'bg-[var(--bg-active)] text-[var(--text-primary)] font-medium'
              : 'text-[var(--text-secondary)] hover:bg-[var(--bg-hover)]'
          }`}
        >
          <span>Unassigned</span>
          <span className="font-mono text-[10.5px] text-[var(--text-muted)]">
            {sizes ? sizes.unassigned ?? 0 : activeResources.filter((r) => !r.collectionId).length}
          </span>
        </button>

        {renderTree(null, 0)}
      </div>

      <Dialog
        open={modalOpen}
        onOpenChange={setModalOpen}
        title={editing ? 'Edit Collection' : 'Create Collection'}
        maxWidth="sm"
      >
        <form onSubmit={handleSave} className="space-y-3">
          <Input
            label="Collection Name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="e.g., Systems Engineering"
            error={error ?? undefined}
          />
          <Textarea
            label="Description"
            rows={2}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Optional scope or purpose..."
          />
          <NativeSelect
            label="Parent Collection"
            value={parentId}
            onChange={(e) => setParentId(e.target.value)}
          >
            <option value="">None (Top-level)</option>
            {activeCollections
              .filter((c) => c.id !== editing?.id)
              .map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
          </NativeSelect>
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="ghost" onClick={() => setModalOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary">
              {editing ? 'Save Changes' : 'Create'}
            </Button>
          </div>
        </form>
      </Dialog>
    </div>
  );
}
