import { useEffect, useState } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import { MOTION_DURATIONS, MOTION_EASING } from '@/styles/motion';
import {
  Archive,
  BookmarkPlus,
  CheckSquare,
  ClipboardPaste,
  ExternalLink,
  FileText,
  FileUp,
  Inbox as InboxIcon,
  Layers,
  PanelRightOpen,
  Search,
  Trash2,
} from 'lucide-react';
import { useSearchParams } from 'react-router-dom';
import { SpatialSurface } from '@/components/ui/SpatialSurface';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { NativeSelect, Textarea } from '@/components/ui/Input';
import { Checkbox } from '@/components/ui/Primitives';
import {
  ContextualActions,
  ItemRow,
  MinimalEmptyState,
  PageHeader,
} from '@/components/ui/WorkspacePrimitives';
import {
  useWorkspaceMutation,
  useWorkspacePreferences,
  useWorkspaceSnapshot,
} from '@/hooks/useWorkspaceData';
import { convertInbox } from '@/services/serverWorkspace';
import { serverMode, workspaceService } from '@/services/workspace';
import { useUIStore } from '@/stores/useUIStore';
import { formatTimestamp, getTodayDateKey } from '@/utils/dates';
import { ACCEPTED_FILE_INPUT_ATTR, validateUploadFile } from '@/utils/filePolicy';
import {
  detectPlatformAndType,
  extractUrlsFromText,
  normalizeUrlForDedupe,
  validateSafeUrl,
} from '@/utils/url';

export function InboxPage() {
  const { data: snapshot } = useWorkspaceSnapshot();
  const { data: prefs } = useWorkspacePreferences();
  const pushToast = useUIStore((s) => s.pushToast);
  const inspectItem = useUIStore((s) => s.inspectItem);
  const [searchParams] = useSearchParams();

  const [captureInput, setCaptureInput] = useState('');
  const [searchQuery, setSearchQuery] = useState('');
  const [kindFilter, setKindFilter] = useState<'all' | 'url' | 'note' | 'file_ref'>('all');
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [activePreviewId, setActivePreviewId] = useState<string | null>(() => searchParams.get('item'));
  const [targetCollectionId, setTargetCollectionId] = useState('');
  const [isDragging, setIsDragging] = useState(false);
  const [showProcessed, setShowProcessed] = useState(false);

  useEffect(() => {
    const paramItem = searchParams.get('item');
    if (paramItem) setActivePreviewId(paramItem);
  }, [searchParams]);

  const createInbox = useWorkspaceMutation((p: Parameters<typeof workspaceService.createInboxItem>[0]) =>
    workspaceService.createInboxItem(p),
  );
  const updateInbox = useWorkspaceMutation(
    ({ id, patch }: { id: string; patch: Parameters<typeof workspaceService.updateInboxItem>[1] }) =>
      workspaceService.updateInboxItem(id, patch),
  );
  const deleteInbox = useWorkspaceMutation((id: string) => workspaceService.softDeleteInboxItem(id));
  const restoreEntity = useWorkspaceMutation((id: string) =>
    workspaceService.restoreEntity('inbox', id),
  );
  const createResource = useWorkspaceMutation((p: Parameters<typeof workspaceService.createResource>[0]) =>
    workspaceService.createResource(p),
  );
  const createNote = useWorkspaceMutation((p: Parameters<typeof workspaceService.createNote>[0]) =>
    workspaceService.createNote(p),
  );
  const createTask = useWorkspaceMutation((p: Parameters<typeof workspaceService.createTask>[0]) =>
    workspaceService.createTask(p),
  );
  const uploadFile = useWorkspaceMutation((file: File) =>
    workspaceService.uploadFile(file, { collectionId: targetCollectionId || null }),
  );

  const convert = useWorkspaceMutation(convertInbox, {successToast:'Inbox item converted'});
  if (!snapshot) return null;

  const tz = prefs?.timezone ?? 'Asia/Kolkata';
  const df = prefs?.dateFormat ?? 'DD MMM YYYY';
  const collections = snapshot.collections.filter((c) => !c.deletedAt && !c.archivedAt);
  const existingUrlSet = new Set(
    snapshot.resources.filter((r) => !r.deletedAt).map((r) => r.normalizedUrl),
  );

  const baseVisibleItems = snapshot.inbox.filter(
    (item) =>
      !item.deletedAt &&
      !item.archivedAt &&
      (showProcessed ? true : item.status === 'unprocessed'),
  );
  const visibleItems = baseVisibleItems.filter((item) => {
    if (kindFilter !== 'all' && item.kind !== kindFilter) return false;
    if (searchQuery.trim()) {
      const q = searchQuery.toLowerCase();
      return (
        item.title.toLowerCase().includes(q) ||
        item.content.toLowerCase().includes(q)
      );
    }
    return true;
  });
  const activePreviewItem =
    visibleItems.find((i) => i.id === activePreviewId) ?? visibleItems[0] ?? null;

  const handleCaptureSubmit = async (rawText: string) => {
    const clean = rawText.trim();
    if (!clean) return;

    const urls = extractUrlsFromText(clean);
    if (urls.length > 0) {
      let duplicates = 0;
      for (const u of urls) {
        const norm = normalizeUrlForDedupe(u);
        if (existingUrlSet.has(norm)) duplicates += 1;
        const det = detectPlatformAndType(u);
        await createInbox.mutateAsync({
          kind: 'url',
          title: det.suggestedTitle,
          content: u,
          url: u,
          sourcePlatform: det.platform,
          status: 'unprocessed',
        });
      }
      pushToast({
        title: `Captured ${urls.length} link(s) to Inbox`,
        description:
          duplicates > 0 ? `${duplicates} already exist in Knowledge Vault.` : undefined,
        variant: duplicates > 0 ? 'warning' : 'success',
      });
    } else {
      await createInbox.mutateAsync({
        kind: 'note',
        title: clean.split('\n')[0].slice(0, 80),
        content: clean,
        status: 'unprocessed',
      });
      pushToast({ title: 'Captured item to Inbox', variant: 'success' });
    }
    setCaptureInput('');
  };

  const handlePasteFromClipboard = async () => {
    if (!navigator.clipboard?.readText) {
      pushToast({
        title: 'Clipboard API unavailable',
        description: 'Paste directly into the capture field below.',
        variant: 'info',
      });
      return;
    }
    try {
      const text = await navigator.clipboard.readText();
      if (!text.trim()) {
        pushToast({ title: 'Clipboard is empty', variant: 'info' });
        return;
      }
      setCaptureInput((prev) => (prev ? `${prev}\n${text}` : text));
    } catch {
      pushToast({
        title: 'Clipboard permission denied',
        description: 'Use Ctrl+V inside the capture box.',
        variant: 'warning',
      });
    }
  };

  const handleFilesDrop = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    let uploadedCount = 0;
    for (const file of Array.from(files)) {
      const policy = validateUploadFile(file);
      if (!policy.valid) {
        pushToast({ title: 'Unsupported file', description: policy.reason, variant: 'error' });
        continue;
      }
      try {
        const uploaded = await uploadFile.mutateAsync(file);
        await createInbox.mutateAsync({
          kind: 'file_ref',
          title: uploaded.attachment.name,
          content: `Uploaded ${uploaded.attachment.fileKind} (${uploaded.attachment.sizeBytes} bytes)`,
          attachmentId: uploaded.attachment.id,
          status: 'unprocessed',
        });
        uploadedCount += 1;
      } catch (err) {
        pushToast({
          title: 'Upload failed',
          description: err instanceof Error ? err.message : 'Unable to store file.',
          variant: 'error',
        });
      }
    }
    if (uploadedCount > 0) {
      pushToast({ title: `Uploaded ${uploadedCount} file(s) and queued in Inbox`, variant: 'success' });
    }
  };

  const convertToResource = async (itemId: string) => {
    const item = snapshot.inbox.find((i) => i.id === itemId);
    if (!item) return;
    const rawUrl = item.url ?? extractUrlsFromText(item.content)[0];
    if (!rawUrl) {
      pushToast({ title: 'No valid URL found on this item', variant: 'warning' });
      return;
    }
    const check = validateSafeUrl(rawUrl);
    if (!check.valid || !check.url || !check.normalizedUrl) {
      pushToast({ title: check.error ?? 'Invalid URL', variant: 'error' });
      return;
    }
    const det = detectPlatformAndType(check.url);
    if (serverMode) {
      await convert.mutateAsync({id:itemId, targetType:'resource',url:check.url,collectionId:targetCollectionId || null});
      return;
    }
    const created = await createResource.mutateAsync({
      title: item.title || det.suggestedTitle,
      url: check.url,
      normalizedUrl: check.normalizedUrl,
      contentType: det.contentType,
      sourcePlatform: det.platform,
      description: '',
      personalNotes: item.content !== check.url ? item.content : '',
      keyTakeaways: '',
      reasonForSaving: 'Triaged from Inbox',
      collectionId: targetCollectionId || null,
      tagIds: [],
      priority: 'medium',
      status: 'unread',
      favorite: false,
      pinned: false,
      relatedNoteIds: [],
      relatedTaskIds: [],
      relatedProjectIds: [],
      relatedTopicIds: [],
      attachmentIds: item.attachmentId ? [item.attachmentId] : [],
    });
    await updateInbox.mutateAsync({
      id: item.id,
      patch: { status: 'processed', convertedTo: { type: 'resource', id: created.id } },
    });
    pushToast({ title: 'Moved to Knowledge Vault', variant: 'success' });
  };

  const convertToTask = async (itemId: string) => {
    const item = snapshot.inbox.find((i) => i.id === itemId);
    if (!item) return;
    const today = getTodayDateKey(tz);
    if (serverMode) {
      await convert.mutateAsync({id:itemId,targetType:'task',dueDate:today,scheduledDate:today});
      return;
    }
    const task = await createTask.mutateAsync({
      title: item.title || item.content.slice(0, 70),
      description: item.content,
      status: 'todo',
      priority: 'medium',
      dueDate: today,
      scheduledDate: today,
      subtasks: [],
      dependencyIds: [],
      projectId: null,
      goalId: null,
      learningTopicId: null,
      resourceIds: [],
      noteIds: [],
      tagIds: [],
      pinnedToday: false,
      sortOrder: 0,
    });
    await updateInbox.mutateAsync({
      id: item.id,
      patch: { status: 'processed', convertedTo: { type: 'task', id: task.id } },
    });
    pushToast({ title: 'Converted to Task', variant: 'success' });
  };

  const convertToNote = async (itemId: string) => {
    const item = snapshot.inbox.find((i) => i.id === itemId);
    if (!item) return;
    if (serverMode) {
      await convert.mutateAsync({id:itemId,targetType:'note',collectionId:targetCollectionId || null});
      return;
    }
    const note = await createNote.mutateAsync({
      title: item.title || 'Inbox Note',
      contentHtml: `<p>${item.content.replace(/</g, '&lt;').replace(/>/g, '&gt;')}</p>`,
      plainText: item.content,
      parentId: null,
      sortOrder: 0,
      collectionId: targetCollectionId || null,
      tagIds: [],
      linkedNoteIds: [],
      linkedResourceIds: [],
      linkedProjectIds: [],
      linkedTopicIds: [],
      attachmentIds: item.attachmentId ? [item.attachmentId] : [],
      revisions: [],
      favorite: false,
      pinned: false,
    });
    await updateInbox.mutateAsync({
      id: item.id,
      patch: { status: 'processed', convertedTo: { type: 'note', id: note.id } },
    });
    pushToast({ title: 'Converted to Note', variant: 'success' });
  };

  const handleBulkConvertResources = async () => {
    for (const id of selectedIds) {
      const item = snapshot.inbox.find((x) => x.id === id);
      if (item && (item.url || extractUrlsFromText(item.content).length > 0)) {
        await convertToResource(id).catch(() => undefined);
      }
    }
    setSelectedIds([]);
  };

  const handleBulkDelete = async () => {
    const deletedCopy = [...selectedIds];
    for (const id of deletedCopy) {
      await deleteInbox.mutateAsync(id);
    }
    setSelectedIds([]);
    pushToast({
      title: `Moved ${deletedCopy.length} item(s) to Trash`,
      variant: 'info',
      actionLabel: 'Undo',
      onAction: () => {
        void Promise.all(deletedCopy.map((id) => restoreEntity.mutateAsync(id)));
      },
    });
  };

  return (
    <div className="space-y-6 w-full">
      <PageHeader
        eyebrow="Capture & Triage"
        title={
          <span className="inline-flex items-center gap-2.5">
            <InboxIcon className="w-5 h-5 text-[var(--accent-starlight)]" />
            <span>Inbox</span>
            <Badge variant="accent">{baseVisibleItems.length} open</Badge>
          </span>
        }
        subtitle="Capture first, organize later. Paste links, write quick thoughts, or drop local files."
        actions={
          <Button
            size="sm"
            variant={showProcessed ? 'secondary' : 'ghost'}
            onClick={() => setShowProcessed((v) => !v)}
          >
            {showProcessed ? 'Hide processed' : 'Show processed'}
          </Button>
        }
      />

      {/* Spatial Capture Console */}
      <SpatialSurface
        level="panel"
        spotlight
        className={`p-4 sm:p-5 space-y-3 transition-colors ${
          isDragging ? 'border-[var(--accent-vibrant)] bg-[var(--accent-soft)]' : ''
        }`}
        onDragOver={(e) => {
          e.preventDefault();
          setIsDragging(true);
        }}
        onDragLeave={() => setIsDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setIsDragging(false);
          void handleFilesDrop(e.dataTransfer.files);
        }}
      >
        <Textarea
          label="Universal Capture"
          rows={3}
          placeholder="Paste one or multiple URLs, jot a note, or drop local files here…"
          value={captureInput}
          onChange={(e) => setCaptureInput(e.target.value)}
        />
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <Button
              size="xs"
              variant="secondary"
              icon={<ClipboardPaste className="w-3.5 h-3.5" />}
              onClick={() => void handlePasteFromClipboard()}
            >
              Paste Clipboard
            </Button>
            <label className="inline-flex h-7 items-center gap-1.5 rounded-[var(--radius-xs)] border border-[var(--border-primary)] bg-[var(--bg-surface)] px-2.5 text-xs text-[var(--text-secondary)] hover:border-[var(--border-active)] hover:text-[var(--text-primary)] cursor-pointer transition-colors">
              <FileUp className="w-3.5 h-3.5" />
              <span>Upload Files</span>
              <input
                type="file"
                multiple
                accept={ACCEPTED_FILE_INPUT_ATTR}
                className="sr-only"
                onChange={(e) => void handleFilesDrop(e.target.files)}
              />
            </label>
          </div>
          <Button
            size="sm"
            variant="primary"
            disabled={!captureInput.trim() || createInbox.isPending}
            onClick={() => void handleCaptureSubmit(captureInput)}
          >
            Capture to Inbox
          </Button>
        </div>
      </SpatialSurface>

      {/* Compact Filter & Bulk Triage Bar */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative min-w-[210px]">
            <Search className="w-3.5 h-3.5 text-[var(--text-muted)] absolute left-2.5 top-2.5" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Filter captures…"
              aria-label="Filter inbox items"
              className="h-8 w-full rounded-[var(--radius-sm)] border border-[var(--border-primary)] bg-[var(--bg-surface)] pl-8 pr-2.5 text-xs text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:border-[var(--border-active)] focus:outline-none"
            />
          </div>
          <div className="inline-flex items-center gap-1 rounded-[var(--radius-sm)] border border-[var(--border-primary)] bg-[var(--bg-subtle)] p-0.5 text-xs">
            {(
              [
                ['all', 'All'],
                ['url', 'Links'],
                ['note', 'Notes'],
                ['file_ref', 'Files'],
              ] as const
            ).map(([k, lbl]) => (
              <button
                key={k}
                type="button"
                onClick={() => setKindFilter(k)}
                className={`px-2.5 py-1 rounded-[var(--radius-xs)] cursor-pointer transition-colors ${
                  kindFilter === k
                    ? 'bg-[var(--bg-elevated)] text-[var(--text-primary)] font-medium shadow-[var(--shadow-sm)]'
                    : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                }`}
              >
                {lbl}
              </button>
            ))}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          {visibleItems.length > 0 && (
            <Checkbox
              checked={visibleItems.length > 0 && selectedIds.length === visibleItems.length}
              onCheckedChange={(checked) =>
                setSelectedIds(checked ? visibleItems.map((i) => i.id) : [])
              }
              label={`Select all (${visibleItems.length})`}
            />
          )}
          <NativeSelect
            aria-label="Target collection for triage"
            value={targetCollectionId}
            onChange={(e) => setTargetCollectionId(e.target.value)}
            className="h-8 w-auto min-w-[180px]"
          >
            <option value="">Target collection: Unassigned</option>
            {collections.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </NativeSelect>
          {selectedIds.length > 0 && (
            <>
              <Button
                size="xs"
                variant="secondary"
                icon={<Layers className="w-3.5 h-3.5" />}
                onClick={() => void handleBulkConvertResources()}
              >
                Save URLs to Vault ({selectedIds.length})
              </Button>
              <Button
                size="xs"
                variant="danger"
                icon={<Trash2 className="w-3.5 h-3.5" />}
                onClick={() => void handleBulkDelete()}
              >
                Delete ({selectedIds.length})
              </Button>
            </>
          )}
        </div>
      </div>

      {/* Master-Detail Capture Queue + Contextual Preview Workbench (Zero Wasted Space) */}
      {visibleItems.length === 0 ? (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
          <div className="lg:col-span-8">
            <MinimalEmptyState
              title="Your inbox is empty"
              description="Paste links, jot notes, or drop local files above to organize them later."
            />
          </div>
          <SpatialSurface level="panel" className="lg:col-span-4 p-4 space-y-2.5 text-xs">
            <div className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[var(--text-muted)]">
              Inbox Workflows
            </div>
            <p className="text-[var(--text-secondary)] leading-relaxed">
              Capture URLs, raw notes, or files rapidly without deciding structure upfront.
            </p>
            <ul className="space-y-1.5 text-[var(--text-muted)] list-disc pl-4">
              <li>URLs convert directly into deduplicated Knowledge Vault resources.</li>
              <li>Notes convert into formatted Tiptap pages with backlinks.</li>
              <li>Ideas convert into scheduled tasks assigned to today.</li>
            </ul>
          </SpatialSurface>
        </div>
      ) : (
        <div className="grid grid-cols-1 xl:grid-cols-[minmax(0,1.4fr)_minmax(330px,0.9fr)] gap-6 items-start">
          <SpatialSurface level="workspace" className="p-3 sm:p-4">
            <AnimatePresence initial={false}>
              {visibleItems.map((item) => {
                const hasUrl = Boolean(item.url || extractUrlsFromText(item.content).length > 0);
                const normUrl = item.url ? normalizeUrlForDedupe(item.url) : '';
                const isDup = Boolean(normUrl && existingUrlSet.has(normUrl));
                const checked = selectedIds.includes(item.id);
                const isPreviewSelected = activePreviewItem?.id === item.id;

                return (
                  <motion.div
                    key={item.id}
                    layout
                    initial={{ opacity: 0, y: 4 }}
                    animate={{ opacity: 1, y: 0 }}
                    exit={{ opacity: 0, height: 0 }}
                    transition={{ duration: MOTION_DURATIONS.base, ease: MOTION_EASING.out }}
                    className={`overflow-hidden rounded-[var(--radius-sm)] transition-colors ${
                      isPreviewSelected
                        ? 'bg-[var(--bg-active)]/55 border border-[var(--accent-border)]/60 px-2 my-1'
                        : ''
                    }`}
                  >
                    <ItemRow
                      className={isPreviewSelected ? 'border-b-0' : ''}
                      actions={
                        <ContextualActions
                          primary={
                            <div className="flex items-center gap-1">
                              {hasUrl && (
                                <Button
                                  size="xs"
                                  variant="ghost"
                                  icon={<BookmarkPlus className="w-3.5 h-3.5" />}
                                  onClick={() => void convertToResource(item.id)}
                                >
                                  To Vault
                                </Button>
                              )}
                              <Button
                                size="xs"
                                variant="ghost"
                                icon={<FileText className="w-3.5 h-3.5" />}
                                onClick={() => void convertToNote(item.id)}
                              >
                                To Note
                              </Button>
                              <Button
                                size="xs"
                                variant="ghost"
                                icon={<CheckSquare className="w-3.5 h-3.5" />}
                                onClick={() => void convertToTask(item.id)}
                              >
                                To Task
                              </Button>
                            </div>
                          }
                          overflow={[
                            {
                              label: 'Open in Context Rail',
                              icon: <PanelRightOpen className="w-3.5 h-3.5" />,
                              onSelect: () => inspectItem({ type: 'inbox', id: item.id }),
                            },
                            {
                              label: 'Archive',
                              icon: <Archive className="w-3.5 h-3.5" />,
                              onSelect: () =>
                                updateInbox.mutate({
                                  id: item.id,
                                  patch: { archivedAt: new Date().toISOString() },
                                }),
                            },
                            {
                              label: 'Move to Trash',
                              danger: true,
                              icon: <Trash2 className="w-3.5 h-3.5" />,
                              onSelect: async () => {
                                await deleteInbox.mutateAsync(item.id);
                                pushToast({
                                  title: 'Moved item to Trash',
                                  variant: 'info',
                                  actionLabel: 'Undo',
                                  onAction: () => restoreEntity.mutate(item.id),
                                });
                              },
                            },
                          ]}
                        />
                      }
                    >
                      <div className="flex items-start gap-2.5 min-w-0">
                        <div className="pt-0.5">
                          <Checkbox
                            checked={checked}
                            onCheckedChange={(val) =>
                              setSelectedIds((prev) =>
                                val ? [...prev, item.id] : prev.filter((x) => x !== item.id),
                              )
                            }
                            ariaLabel={`Select ${item.title}`}
                          />
                        </div>
                        <button
                          type="button"
                          onClick={() => setActivePreviewId(item.id)}
                          className="min-w-0 flex-1 text-left space-y-0.5 cursor-pointer"
                        >
                          <div className="flex items-center gap-1.5 flex-wrap">
                            <span className="text-[14px] font-medium text-[var(--text-primary)] break-words">
                              {item.title}
                            </span>
                            <Badge variant="neutral">{item.kind}</Badge>
                            {isDup && <Badge variant="warning">Already in Vault</Badge>}
                            {item.status === 'processed' && <Badge variant="success">Processed</Badge>}
                          </div>
                          <p className="text-[12.5px] text-[var(--text-muted)] line-clamp-2 break-all">
                            {item.content} · {formatTimestamp(item.createdAt, tz, df)}
                          </p>
                        </button>
                      </div>
                    </ItemRow>
                  </motion.div>
                );
              })}
            </AnimatePresence>
          </SpatialSurface>

          {/* Inline Capture Processing Preview Panel */}
          {activePreviewItem && (
            <SpatialSurface level="panel" spotlight className="p-5 space-y-4 xl:sticky xl:top-4">
              <div className="flex items-start justify-between gap-2 border-b border-[var(--border-subtle)] pb-3">
                <div className="min-w-0 space-y-1">
                  <div className="flex items-center gap-1.5 flex-wrap">
                    <Badge variant="accent">{activePreviewItem.kind}</Badge>
                    <Badge variant={activePreviewItem.status === 'processed' ? 'success' : 'neutral'}>
                      {activePreviewItem.status}
                    </Badge>
                  </div>
                  <h2 className="text-[15px] font-semibold text-[var(--text-primary)] break-words">
                    {activePreviewItem.title}
                  </h2>
                  <p className="font-mono text-[11px] text-[var(--text-muted)]">
                    Captured {formatTimestamp(activePreviewItem.createdAt, tz, df)}
                  </p>
                </div>
                <Button
                  size="xs"
                  variant="ghost"
                  icon={<PanelRightOpen className="w-3.5 h-3.5" />}
                  aria-label="Inspect in context rail"
                  onClick={() => inspectItem({ type: 'inbox', id: activePreviewItem.id })}
                />
              </div>

              <div className="rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3.5 text-xs text-[var(--text-secondary)] whitespace-pre-wrap break-words max-h-[260px] overflow-y-auto leading-relaxed">
                {activePreviewItem.content}
              </div>

              {activePreviewItem.url && (
                <a
                  href={activePreviewItem.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1.5 text-xs text-[var(--accent-starlight)] hover:underline break-all"
                >
                  <ExternalLink className="w-3.5 h-3.5 shrink-0" />
                  <span>{activePreviewItem.url}</span>
                </a>
              )}

              <div className="space-y-2 pt-2 border-t border-[var(--border-subtle)]">
                <div className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[var(--text-muted)]">
                  Triage Actions
                </div>
                <div className="flex flex-wrap gap-2">
                  {Boolean(
                    activePreviewItem.url || extractUrlsFromText(activePreviewItem.content).length > 0,
                  ) && (
                    <Button
                      size="xs"
                      variant="primary"
                      icon={<BookmarkPlus className="w-3.5 h-3.5" />}
                      onClick={() => void convertToResource(activePreviewItem.id)}
                    >
                      Save to Vault
                    </Button>
                  )}
                  <Button
                    size="xs"
                    variant="secondary"
                    icon={<FileText className="w-3.5 h-3.5" />}
                    onClick={() => void convertToNote(activePreviewItem.id)}
                  >
                    Convert to Note
                  </Button>
                  <Button
                    size="xs"
                    variant="secondary"
                    icon={<CheckSquare className="w-3.5 h-3.5" />}
                    onClick={() => void convertToTask(activePreviewItem.id)}
                  >
                    Convert to Task
                  </Button>
                  <Button
                    size="xs"
                    variant="ghost"
                    icon={<Archive className="w-3.5 h-3.5" />}
                    onClick={() =>
                      updateInbox.mutate({
                        id: activePreviewItem.id,
                        patch: { archivedAt: new Date().toISOString() },
                      })
                    }
                  >
                    Archive
                  </Button>
                </div>
              </div>
            </SpatialSurface>
          )}
        </div>
      )}
    </div>
  );
}
