import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { ArrowLeft, ExternalLink, Save, Star, Trash2 } from 'lucide-react';
import { BacklinksPanel } from '@/components/shared/BacklinksPanel';
import { PriorityBadge, ResourceStatusBadge } from '@/components/shared/StatusBadge';
import { TagSelector } from '@/components/shared/TagSelector';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Input, NativeSelect, Textarea } from '@/components/ui/Input';
import { SpatialSurface } from '@/components/ui/SpatialSurface';
import { MinimalEmptyState, PageHeader, SectionDivider } from '@/components/ui/WorkspacePrimitives';
import {
  useWorkspaceMutation,
  useWorkspacePreferences,
  useWorkspaceSnapshot,
} from '@/hooks/useWorkspaceData';
import { useQuery } from '@tanstack/react-query';
import { loadResource } from '@/services/serverWorkspace';
import { serverMode, workspaceService } from '@/services/workspace';
import { useUIStore } from '@/stores/useUIStore';
import type { Priority, ResourceStatus } from '@/types/domain';
import { formatTimestamp } from '@/utils/dates';

export function ResourceDetailPage() {
  const { resourceId } = useParams<{ resourceId: string }>();
  const navigate = useNavigate();
  const { data: snapshot } = useWorkspaceSnapshot();
  const { data: prefs } = useWorkspacePreferences();
  const pushToast = useUIStore((s) => s.pushToast);

  const detail = useQuery({
    queryKey:['server','resource',resourceId],enabled:serverMode && !!resourceId,gcTime:0,retry:false,
    queryFn:({signal}) => loadResource(resourceId!,signal),
  });
  const resource = serverMode ? detail.data : snapshot?.resources.find((r) => r.id === resourceId && !r.deletedAt);

  const [title, setTitle] = useState('');
  const [url, setUrl] = useState('');
  const [status, setStatus] = useState<ResourceStatus>('unread');
  const [priority, setPriority] = useState<Priority>('medium');
  const [collectionId, setCollectionId] = useState('');
  const [reason, setReason] = useState('');
  const [personalNotes, setPersonalNotes] = useState('');
  const [keyTakeaways, setKeyTakeaways] = useState('');
  const [tagIds, setTagIds] = useState<string[]>([]);
  const [relatedProjectIds, setRelatedProjectIds] = useState<string[]>([]);

  useEffect(() => {
    if (!resource) return;
    setTitle(resource.title);
    setUrl(resource.url);
    setStatus(resource.status);
    setPriority(resource.priority);
    setCollectionId(resource.collectionId ?? '');
    setReason(resource.reasonForSaving);
    setPersonalNotes(resource.personalNotes);
    setKeyTakeaways(resource.keyTakeaways);
    setTagIds(resource.tagIds);
    setRelatedProjectIds(resource.relatedProjectIds);
  }, [resource]);

  const updateResource = useWorkspaceMutation(
    ({ id, patch }: { id: string; patch: Parameters<typeof workspaceService.updateResource>[1] }) =>
      workspaceService.updateResource(id, patch),
  );
  const deleteResource = useWorkspaceMutation((id: string) =>
    workspaceService.softDeleteResource(id),
  );
  const restoreResource = useWorkspaceMutation((id: string) =>
    workspaceService.restoreEntity('resource', id),
  );

  if (!snapshot || detail.isLoading) return null;
  if (detail.isError) return <Button onClick={() => void detail.refetch()}>Retry resource</Button>;

  if (!resource) {
    return (
      <MinimalEmptyState
        title="Resource not found"
        description="This resource may have been deleted or moved to Trash."
        action={
          <Button size="sm" variant="secondary" onClick={() => navigate('/knowledge/vault')}>
            Back to Knowledge Vault
          </Button>
        }
      />
    );
  }

  const tz = prefs?.timezone ?? 'Asia/Kolkata';
  const df = prefs?.dateFormat ?? 'DD MMM YYYY';
  const collections = snapshot.collections.filter((c) => !c.deletedAt);
  const projects = snapshot.projects.filter((p) => !p.deletedAt);

  const handleSave = async () => {
    try {
      await updateResource.mutateAsync({
        id: resource.id,
        patch: {
          title: title.trim() || resource.title,
          url,
          status,
          priority,
          collectionId: collectionId || null,
          reasonForSaving: reason,
          personalNotes,
          keyTakeaways,
          tagIds,
          relatedProjectIds,
        },
      });
      pushToast({ title: 'Resource details saved', variant: 'success' });
    } catch (err) {
      pushToast({
        title: 'Validation error',
        description: err instanceof Error ? err.message : 'Unable to save',
        variant: 'error',
      });
    }
  };

  return (
    <div className="space-y-6 w-full">
      <PageHeader
        eyebrow="Knowledge Vault"
        title={
          <span className="inline-flex items-center gap-2.5 min-w-0">
            <Button
              size="sm"
              variant="ghost"
              icon={<ArrowLeft className="w-4 h-4" />}
              onClick={() => navigate('/knowledge/vault')}
            >
              Vault
            </Button>
            <span className="text-[var(--text-muted)]">/</span>
            <span className="truncate">{resource.title}</span>
          </span>
        }
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <a
              href={resource.url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex h-8 items-center gap-1.5 rounded-[var(--radius-sm)] border border-[var(--border-primary)] bg-[var(--bg-elevated)] px-3 text-[13px] font-medium text-[var(--text-primary)] hover:border-[var(--border-active)] hover:bg-[var(--bg-floating)] transition-colors"
            >
              Open Original <ExternalLink className="w-3.5 h-3.5" />
            </a>
            <Button
              size="sm"
              variant="secondary"
              icon={
                <Star
                  className={`w-3.5 h-3.5 ${
                    resource.favorite
                      ? 'fill-[var(--status-warning)] text-[var(--status-warning)]'
                      : ''
                  }`}
                />
              }
              onClick={() =>
                updateResource.mutate({ id: resource.id, patch: { favorite: !resource.favorite } })
              }
            >
              {resource.favorite ? 'Favorited' : 'Favorite'}
            </Button>
            <Button
              size="sm"
              variant="primary"
              icon={<Save className="w-3.5 h-3.5" />}
              loading={updateResource.isPending}
              onClick={() => void handleSave()}
            >
              Save Changes
            </Button>
            <Button
              size="sm"
              variant="danger"
              icon={<Trash2 className="w-3.5 h-3.5" />}
              onClick={async () => {
                await deleteResource.mutateAsync(resource.id);
                pushToast({
                  title: 'Moved resource to Trash',
                  variant: 'info',
                  actionLabel: 'Undo',
                  onAction: () => restoreResource.mutate(resource.id),
                });
                navigate('/knowledge/vault');
              }}
            >
              Delete
            </Button>
          </div>
        }
      />

      <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_316px] gap-6 items-start">
        <SpatialSurface level="workspace" className="p-5 sm:p-6 space-y-6">
          <div className="space-y-4">
            <Input label="Title" value={title} onChange={(e) => setTitle(e.target.value)} />
            <Input label="Original URL" mono value={url} onChange={(e) => setUrl(e.target.value)} />
            <Input
              label="Reason for Saving"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
            />
            <Textarea
              label="Key Takeaways"
              rows={3}
              value={keyTakeaways}
              onChange={(e) => setKeyTakeaways(e.target.value)}
              placeholder="Distill core takeaways..."
            />
            <Textarea
              label="Personal Annotations & Notes"
              rows={6}
              value={personalNotes}
              onChange={(e) => setPersonalNotes(e.target.value)}
              placeholder="Capture your reflections, equations, or follow-up questions..."
            />
          </div>

          <SectionDivider />

          <div className="space-y-3">
            <h2 className="text-[13px] font-medium text-[var(--text-primary)]">Linked Projects</h2>
            {projects.length === 0 ? (
              <p className="text-xs text-[var(--text-muted)]">No projects available yet.</p>
            ) : (
              <div className="flex flex-wrap gap-2">
                {projects.map((p) => {
                  const active = relatedProjectIds.includes(p.id);
                  return (
                    <button
                      key={p.id}
                      type="button"
                      onClick={() =>
                        setRelatedProjectIds((prev) =>
                          active ? prev.filter((x) => x !== p.id) : [...prev, p.id],
                        )
                      }
                      className={`rounded-[6px] border px-2.5 py-1 text-xs cursor-pointer transition-colors ${
                        active
                          ? 'bg-[var(--accent-soft)] border-[var(--accent-border)] text-[var(--accent-primary)] font-medium'
                          : 'bg-transparent border-[var(--border-subtle)] text-[var(--text-secondary)] hover:bg-[var(--bg-hover)]'
                      }`}
                    >
                      {p.name}
                    </button>
                  );
                })}
              </div>
            )}
            {relatedProjectIds.length > 0 && (
              <div className="flex flex-wrap gap-3 text-xs pt-1">
                {relatedProjectIds.map((pid) => {
                  const p = projects.find((x) => x.id === pid);
                  if (!p) return null;
                  return (
                    <Link
                      key={pid}
                      to={`/execution/projects/${pid}`}
                      className="text-[var(--accent-primary)] hover:underline"
                    >
                      Open {p.name} →
                    </Link>
                  );
                })}
              </div>
            )}
          </div>
        </SpatialSurface>

        <SpatialSurface level="panel" className="p-5 space-y-6">
          <aside className="space-y-6">
          <div className="space-y-3.5">
            <div className="flex items-center gap-2">
              <ResourceStatusBadge status={status} />
              <PriorityBadge priority={priority} />
              <Badge>{resource.sourcePlatform}</Badge>
            </div>

            <NativeSelect
              label="Status"
              value={status}
              onChange={(e) => setStatus(e.target.value as ResourceStatus)}
            >
              <option value="unread">Unread</option>
              <option value="in_progress">In Progress</option>
              <option value="completed">Completed</option>
              <option value="reference">Reference</option>
              <option value="archived">Archived</option>
            </NativeSelect>

            <NativeSelect
              label="Priority"
              value={priority}
              onChange={(e) => setPriority(e.target.value as Priority)}
            >
              <option value="urgent">Urgent</option>
              <option value="high">High</option>
              <option value="medium">Medium</option>
              <option value="low">Low</option>
              <option value="none">None</option>
            </NativeSelect>

            <NativeSelect
              label="Collection"
              value={collectionId}
              onChange={(e) => setCollectionId(e.target.value)}
            >
              <option value="">Unassigned</option>
              {collections.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </NativeSelect>

            <div className="space-y-1">
              <span className="text-xs font-medium text-[var(--text-secondary)]">Tags</span>
              <TagSelector selectedTagIds={tagIds} onChange={setTagIds} />
            </div>

            <div className="border-t border-[var(--border-subtle)] pt-3 text-[11.5px] text-[var(--text-muted)] space-y-1">
              <div>Added: {formatTimestamp(resource.createdAt, tz, df)}</div>
              <div>Updated: {formatTimestamp(resource.updatedAt, tz, df)}</div>
            </div>
          </div>

          <SectionDivider />

          <BacklinksPanel entityType="resource" entityId={resource.id} />
          </aside>
        </SpatialSurface>
      </div>
    </div>
  );
}
