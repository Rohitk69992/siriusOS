import { useEffect, useState } from 'react';
import { Sparkles } from 'lucide-react';
import { TagSelector } from '@/components/shared/TagSelector';
import { Button } from '@/components/ui/Button';
import { Dialog } from '@/components/ui/Dialog';
import { Input, NativeSelect, Textarea } from '@/components/ui/Input';
import { useWorkspaceMutation, useWorkspaceSnapshot } from '@/hooks/useWorkspaceData';
import { fetchSimulatedLinkMetadata } from '@/services/mock/metadataService';
import { serverMode, workspaceService } from '@/services/workspace';
import { useUIStore } from '@/stores/useUIStore';
import type { Priority, Resource, ResourceContentType, ResourceStatus, SourcePlatform } from '@/types/domain';
import { parseUrlListImport, toResourceCreationPayload } from '@/utils/import';
import { validateSafeUrl } from '@/utils/url';

export function ResourceModal({
  open,
  onOpenChange,
  editing,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  editing?: Resource | null;
}) {
  const { data: snapshot } = useWorkspaceSnapshot();
  const pushToast = useUIStore((s) => s.pushToast);

  const [mode, setMode] = useState<'single' | 'bulk'>('single');
  const [url, setUrl] = useState('');
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [reasonForSaving, setReasonForSaving] = useState('');
  const [personalNotes, setPersonalNotes] = useState('');
  const [collectionId, setCollectionId] = useState('');
  const [tagIds, setTagIds] = useState<string[]>([]);
  const [priority, setPriority] = useState<Priority>('medium');
  const [status, setStatus] = useState<ResourceStatus>('unread');
  const [platform, setPlatform] = useState<SourcePlatform>('web');
  const [contentType, setContentType] = useState<ResourceContentType>('article');
  const [estimatedMinutes, setEstimatedMinutes] = useState('15');
  const [bulkUrlsText, setBulkUrlsText] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [simHint, setSimHint] = useState<string | null>(null);
  const [fetchingMeta, setFetchingMeta] = useState(false);

  const createResource = useWorkspaceMutation((p: Parameters<typeof workspaceService.createResource>[0]) =>
    workspaceService.createResource(p),
  );
  const updateResource = useWorkspaceMutation(
    ({ id, patch }: { id: string; patch: Partial<Resource> }) =>
      workspaceService.updateResource(id, patch),
  );
  const bulkImport = useWorkspaceMutation((items: Array<Omit<Resource, 'id' | 'createdAt' | 'updatedAt'>>) =>
    workspaceService.bulkImportResources(items),
  );

  useEffect(() => {
    if (!open) return;
    setError(null);
    setSimHint(null);
    if (editing) {
      setMode('single');
      setUrl(editing.url);
      setTitle(editing.title);
      setDescription(editing.description);
      setReasonForSaving(editing.reasonForSaving);
      setPersonalNotes(editing.personalNotes);
      setCollectionId(editing.collectionId ?? '');
      setTagIds(editing.tagIds);
      setPriority(editing.priority);
      setStatus(editing.status);
      setPlatform(editing.sourcePlatform);
      setContentType(editing.contentType);
      setEstimatedMinutes(editing.estimatedMinutes ? String(editing.estimatedMinutes) : '');
    } else {
      setUrl('');
      setTitle('');
      setDescription('');
      setReasonForSaving('');
      setPersonalNotes('');
      setCollectionId('');
      setTagIds([]);
      setPriority('medium');
      setStatus('unread');
      setPlatform('web');
      setContentType('article');
      setEstimatedMinutes('15');
      setBulkUrlsText('');
    }
  }, [open, editing]);

  const collections = (snapshot?.collections ?? []).filter((c) => !c.deletedAt && !c.archivedAt);

  const handleSimulatedLookup = async () => {
    setError(null);
    setFetchingMeta(true);
    try {
      const meta = await fetchSimulatedLinkMetadata(url);
      setUrl(meta.url);
      if (!title.trim()) setTitle(meta.title);
      setPlatform(meta.platform);
      setContentType(meta.contentType);
      if (meta.estimatedMinutes) setEstimatedMinutes(String(meta.estimatedMinutes));
      setSimHint(meta.note);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Invalid URL');
    } finally {
      setFetchingMeta(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    if (mode === 'bulk' && !editing) {
      const rows = parseUrlListImport(bulkUrlsText, serverMode ? [] : snapshot?.resources ?? []);
      if (serverMode && rows.some(row => row.error)) {
        setError('Correct the invalid URLs before importing. Nothing was sent.');
        return;
      }
      const validRows = rows.filter((r) => !r.error && !r.duplicateOfExistingId);
      if (validRows.length === 0) {
        setError('No new valid URLs detected in bulk input.');
        return;
      }
      const payloads = validRows.map((r) => toResourceCreationPayload(r, collectionId || null));
      const res = await bulkImport.mutateAsync(payloads);
      pushToast({
        title: `Imported ${res.imported} resource(s)`,
        description:
          res.skippedDuplicates > 0
            ? `Skipped ${res.skippedDuplicates} duplicate URL(s).`
            : undefined,
        variant: 'success',
      });
      onOpenChange(false);
      return;
    }

    const urlCheck = validateSafeUrl(url);
    if (!urlCheck.valid || !urlCheck.url || !urlCheck.normalizedUrl) {
      setError(urlCheck.error ?? 'Please provide a valid http:// or https:// URL.');
      return;
    }

    const finalTitle = title.trim() || urlCheck.url;
    const estNum = estimatedMinutes ? Number(estimatedMinutes) : undefined;

    try {
      if (editing) {
        await updateResource.mutateAsync({
          id: editing.id,
          patch: {
            title: finalTitle,
            url: urlCheck.url,
            description: description.trim(),
            reasonForSaving: reasonForSaving.trim(),
            personalNotes: personalNotes.trim(),
            collectionId: collectionId || null,
            tagIds,
            priority,
            status,
            sourcePlatform: platform,
            contentType,
            estimatedMinutes: estNum,
          },
        });
        pushToast({ title: 'Resource updated', variant: 'success' });
      } else {
        await createResource.mutateAsync({
          title: finalTitle,
          url: urlCheck.url,
          normalizedUrl: urlCheck.normalizedUrl,
          contentType,
          sourcePlatform: platform,
          description: description.trim(),
          personalNotes: personalNotes.trim(),
          keyTakeaways: '',
          reasonForSaving: reasonForSaving.trim(),
          collectionId: collectionId || null,
          tagIds,
          priority,
          status,
          estimatedMinutes: estNum,
          favorite: false,
          pinned: false,
          relatedNoteIds: [],
          relatedTaskIds: [],
          relatedProjectIds: [],
          relatedTopicIds: [],
          attachmentIds: [],
        });
        pushToast({ title: 'Saved resource to Knowledge Vault', variant: 'success' });
      }
      onOpenChange(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to save resource.');
    }
  };

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={editing ? 'Edit Resource' : 'Save Resource to Knowledge Vault'}
      description="Store URLs with structured context, collections, tags, and duplicate protection."
      maxWidth="lg"
    >
      {!editing && (
        <div className="flex gap-1.5 mb-3">
          <Button
            size="xs"
            variant={mode === 'single' ? 'primary' : 'secondary'}
            onClick={() => setMode('single')}
          >
            Single Resource
          </Button>
          <Button
            size="xs"
            variant={mode === 'bulk' ? 'primary' : 'secondary'}
            onClick={() => setMode('bulk')}
          >
            Bulk URL Capture
          </Button>
        </div>
      )}

      <form onSubmit={handleSubmit} className="space-y-3">
        {mode === 'bulk' && !editing ? (
          <>
            <Textarea
              label="URLs (one per line)"
              rows={6}
              mono
              value={bulkUrlsText}
              onChange={(e) => setBulkUrlsText(e.target.value)}
              placeholder={'https://arxiv.org/abs/2307.09288\nhttps://github.com/karpathy/llm.c'}
              error={error ?? undefined}
            />
            <NativeSelect
              label="Assign Collection"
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
          </>
        ) : (
          <>
            <div className="flex items-end gap-2">
              <div className="flex-1">
                <Input
                  label="Original URL"
                  mono
                  placeholder="https://..."
                  value={url}
                  onChange={(e) => setUrl(e.target.value)}
                  error={error ?? undefined}
                />
              </div>
              {!serverMode && <Button
                type="button"
                variant="secondary"
                size="sm"
                loading={fetchingMeta}
                icon={<Sparkles className="w-3.5 h-3.5 text-[var(--accent-primary)]" />}
                onClick={() => void handleSimulatedLookup()}
                disabled={!url.trim()}
              >
                Parse URL (Mock)
              </Button>}
            </div>

            {simHint && (
              <p className="text-[11.5px] text-[var(--accent-primary)] bg-[var(--accent-soft)] rounded px-2.5 py-1">
                {simHint}
              </p>
            )}

            <Input
              label="Title"
              placeholder="Resource title"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
            />

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5">
              <NativeSelect
                label="Platform"
                value={platform}
                onChange={(e) => setPlatform(e.target.value as SourcePlatform)}
              >
                <option value="youtube">YouTube</option>
                <option value="linkedin">LinkedIn</option>
                <option value="github">GitHub</option>
                <option value="arxiv">arXiv</option>
                <option value="medium">Medium</option>
                <option value="substack">Substack</option>
                <option value="docs">Documentation</option>
                <option value="web">Web</option>
              </NativeSelect>

              <NativeSelect
                label="Content Type"
                value={contentType}
                onChange={(e) => setContentType(e.target.value as ResourceContentType)}
              >
                <option value="youtube">YouTube Video</option>
                <option value="linkedin">LinkedIn Post</option>
                <option value="github">GitHub Repo</option>
                <option value="article">Article</option>
                <option value="blog">Blog</option>
                <option value="paper">Research Paper</option>
                <option value="course">Course</option>
                <option value="documentation">Documentation</option>
                <option value="website">Website</option>
                <option value="pdf">PDF</option>
                <option value="image">Image</option>
                <option value="other">Other</option>
              </NativeSelect>

              <NativeSelect
                label="Status"
                value={status}
                onChange={(e) => setStatus(e.target.value as ResourceStatus)}
              >
                <option value="unread">Unread</option>
                <option value="in_progress">In progress</option>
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
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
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
              <Input
                label="Est. Consumption (minutes)"
                type="number"
                min={1}
                value={estimatedMinutes}
                onChange={(e) => setEstimatedMinutes(e.target.value)}
              />
            </div>

            <Input
              label="Reason for Saving"
              placeholder="Why does this matter to your learning or project?"
              value={reasonForSaving}
              onChange={(e) => setReasonForSaving(e.target.value)}
            />

            <Textarea
              label="Description / Personal Notes"
              rows={2}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Concise summary or annotation..."
            />

            <div className="space-y-1">
              <span className="text-xs font-medium text-[var(--text-secondary)]">Tags</span>
              <TagSelector selectedTagIds={tagIds} onChange={setTagIds} />
            </div>
          </>
        )}

        <div className="flex justify-end gap-2 pt-3 border-t border-[var(--border-subtle)]">
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button type="submit" variant="primary">
            {editing ? 'Update Resource' : mode === 'bulk' ? 'Import URLs' : 'Save Resource'}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
