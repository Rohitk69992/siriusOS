import { lazy, Suspense, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { AnimatePresence, motion } from 'motion/react';
import {
  Archive,
  Download,
  Edit2,
  Eye,
  File,
  FileText,
  FileUp,
  Image as ImageIcon,
  LayoutGrid,
  List,
  Star,
  Trash2,
} from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import { SpatialSurface } from '@/components/ui/SpatialSurface';
import { Button } from '@/components/ui/Button';
import { Dialog } from '@/components/ui/Dialog';
import { Skeleton } from '@/components/ui/Feedback';
import { Input, NativeSelect } from '@/components/ui/Input';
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
import { attachmentUrl } from '@/services/fileStorage';
import { serverMode, MAX_PROTOTYPE_FILE_BYTES, workspaceService } from '@/services/workspace';
import { useUIStore } from '@/stores/useUIStore';
import type { Attachment, FileKind } from '@/types/domain';
import { formatTimestamp } from '@/utils/dates';
import { triggerBlobDownload } from '@/utils/export';
import {
  ACCEPTED_FILE_INPUT_ATTR,
  SUPPORTED_FILES_DESCRIPTION,
  validateUploadFile,
} from '@/utils/filePolicy';
import { formatBytes } from '@/utils/hash';

const LazyPdfViewerModal = lazy(() =>
  import('./PdfViewerModal').then((m) => ({ default: m.PdfViewerModal })),
);

export function DigitalLibraryPage() {
  const [searchParams] = useSearchParams();
  const [viewMode, setViewMode] = useState<'grid' | 'list'>('grid');
  const { data: snapshot } = useWorkspaceSnapshot();
  const { data: prefs } = useWorkspacePreferences();
  const pushToast = useUIStore((s) => s.pushToast);
  const inspectItem = useUIStore((s) => s.inspectItem);

  const [search, setSearch] = useState('');
  const [kindFilter, setKindFilter] = useState<FileKind | 'all'>('all');
  const [collectionFilter, setCollectionFilter] = useState<string>('all');
  const [isDragging, setIsDragging] = useState(false);
  const [uploadProgress, setUploadProgress] = useState<{
    completed: number;
    total: number;
    fileName: string;
  } | null>(null);

  const [activeAttachment, setActiveAttachment] = useState<Attachment | null>(null);
  const [activeBlob, setActiveBlob] = useState<Blob | null>(null);
  const [activeObjectUrl, setActiveObjectUrl] = useState<string | null>(null);
  const [activeTextContent, setActiveTextContent] = useState<string>('');
  const [pdfModalOpen, setPdfModalOpen] = useState(false);
  const [genericPreviewOpen, setGenericPreviewOpen] = useState(false);
  const [renamingAttachment, setRenamingAttachment] = useState<Attachment | null>(null);
  const [renameDraft, setRenameDraft] = useState('');

  const uploadFile = useWorkspaceMutation((file: File) =>
    workspaceService.uploadFile(file, {
      collectionId: collectionFilter !== 'all' ? collectionFilter : null,
    }),
  );
  const updateAttachment = useWorkspaceMutation(
    ({ id, patch }: { id: string; patch: Partial<Attachment> }) =>
      workspaceService.updateAttachment(id, patch),
  );
  const deleteAttachment = useWorkspaceMutation((id: string) =>
    workspaceService.softDeleteAttachment(id),
  );
  const restoreAttachment = useWorkspaceMutation((id: string) =>
    workspaceService.restoreEntity('attachment', id),
  );

  // Clean up Object URLs safely when modal closes or attachment changes
  useEffect(() => {
    return () => {
      if (activeObjectUrl) URL.revokeObjectURL(activeObjectUrl);
    };
  }, [activeObjectUrl]);

  useEffect(() => {
    const itemId = searchParams.get('item');
    if (itemId && snapshot) {
      const target = snapshot.attachments.find((a) => a.id === itemId && !a.deletedAt);
      if (target) void openPreview(target);
    }
  }, [searchParams, snapshot?.attachments.length]);

  const handleUploadFiles = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    const list = Array.from(files);
    for (let idx = 0; idx < list.length; idx += 1) {
      const file = list[idx];
      setUploadProgress({ completed: idx, total: list.length, fileName: file.name });
      if (file.size > MAX_PROTOTYPE_FILE_BYTES) {
        pushToast({
          title: 'File exceeds upload limit',
          description: `"${file.name}" is larger than 50 MB.`,
          variant: 'error',
        });
        continue;
      }
      const policy = validateUploadFile(file);
      if (!policy.valid) {
        pushToast({
          title: 'Unsupported file',
          description: policy.reason,
          variant: 'error',
        });
        continue;
      }
      try {
        const res = await uploadFile.mutateAsync(file);
        setUploadProgress({ completed: idx + 1, total: list.length, fileName: file.name });
        if (res.duplicateOf) {
          pushToast({
            title: `Uploaded "${res.attachment.name}"`,
            description: `Matches SHA-256 content of existing "${res.duplicateOf.name}".`,
            variant: 'warning',
          });
        } else {
          pushToast({ title: `Uploaded "${res.attachment.name}"`, variant: 'success' });
        }
      } catch (err) {
        pushToast({
          title: 'Upload failed',
          description: err instanceof Error ? err.message : 'Storage write error',
          variant: 'error',
        });
      }
    }
    setUploadProgress(null);
  };

  const openPreview = async (att: Attachment) => {
    if (serverMode && att.fileKind === 'pdf') {
      setActiveBlob(null);
      setActiveAttachment(att);
      setPdfModalOpen(true);
      return;
    }
    if (serverMode && att.fileKind === 'other') {
      if (activeObjectUrl) URL.revokeObjectURL(activeObjectUrl);
      setActiveAttachment(att);
      setActiveBlob(null);
      setActiveObjectUrl(null);
      setActiveTextContent('');
      setGenericPreviewOpen(true);
      return;
    }
    const blob = await workspaceService.getAttachmentBlob(att.id);
    if (!blob) {
      pushToast({
        title: 'File binary unavailable',
        description: 'The file for this entry could not be found.',
        variant: 'error',
      });
      return;
    }

    if (activeObjectUrl) URL.revokeObjectURL(activeObjectUrl);
    setActiveAttachment(att);
    setActiveBlob(blob);

    if (att.fileKind === 'pdf') {
      setPdfModalOpen(true);
      return;
    }

    if (att.fileKind === 'image') {
      setActiveObjectUrl(URL.createObjectURL(blob));
      setActiveTextContent('');
      setGenericPreviewOpen(true);
      return;
    }

    if (att.fileKind === 'markdown' || att.fileKind === 'text') {
      setActiveObjectUrl(null);
      setActiveTextContent(await blob.text());
      setGenericPreviewOpen(true);
      return;
    }

    setActiveObjectUrl(null);
    setActiveTextContent('');
    setGenericPreviewOpen(true);
  };

  const handleDownload = async (att: Attachment) => {
    if (serverMode) {
      const link = document.createElement('a');
      link.href = attachmentUrl(att.id, 'download');
      link.download = att.originalName;
      link.click();
      return;
    }
    const blob = await workspaceService.getAttachmentBlob(att.id);
    if (!blob) {
      pushToast({ title: 'Binary blob missing from IndexedDB', variant: 'error' });
      return;
    }
    triggerBlobDownload(att.originalName || att.name, blob);
  };

  if (!snapshot) return null;

  const tz = prefs?.timezone ?? 'Asia/Kolkata';
  const df = prefs?.dateFormat ?? 'DD MMM YYYY';
  const collections = snapshot.collections.filter((c) => !c.deletedAt);

  const visibleFiles = snapshot.attachments.filter((a) => {
    if (a.deletedAt || a.archivedAt) return false;
    if (kindFilter !== 'all' && a.fileKind !== kindFilter) return false;
    if (collectionFilter !== 'all' && a.collectionId !== collectionFilter) return false;
    if (search.trim()) {
      const q = search.toLowerCase();
      if (
        !a.name.toLowerCase().includes(q) &&
        !(a.extractedTextSnippet ?? '').toLowerCase().includes(q)
      ) {
        return false;
      }
    }
    return true;
  });

  const totalBytes = visibleFiles.reduce((acc, f) => acc + f.sizeBytes, 0);

  return (
    <div className="space-y-6 w-full">
      <PageHeader
        eyebrow="Private Document Vault"
        title="Digital Library"
        subtitle="Encrypted local-authority PDFs, images, text notes, and preserved archives."
        actions={
          <div className="flex flex-wrap items-center gap-2.5">
            <span className="rounded-full border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-2.5 py-1 text-xs font-mono text-[var(--text-secondary)] tabular-nums">
              {visibleFiles.length} {visibleFiles.length === 1 ? 'file' : 'files'} · {formatBytes(totalBytes)}
            </span>
            <label className="inline-flex h-8 items-center gap-1.5 rounded-[var(--radius-sm)] border border-[var(--accent-border)] bg-[var(--accent-primary)] px-3 text-[13px] font-medium text-[var(--text-on-accent)] hover:bg-[var(--accent-hover)] shadow-[var(--shadow-sm)] cursor-pointer transition-colors">
              <FileUp className="w-4 h-4" />
              <span>Upload Files</span>
              <input
                type="file"
                multiple
                accept={ACCEPTED_FILE_INPUT_ATTR}
                className="sr-only"
                onChange={(e) => void handleUploadFiles(e.target.files)}
              />
            </label>
          </div>
        }
      />

      {/* Celestial Drag & Drop Intake */}
      <SpatialSurface
        level="panel"
        onDragOver={(e) => {
          e.preventDefault();
          setIsDragging(true);
        }}
        onDragLeave={() => setIsDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setIsDragging(false);
          void handleUploadFiles(e.dataTransfer.files);
        }}
        className={`rounded-[var(--radius-md)] border border-dashed px-4 py-4 text-center text-xs transition-[border-color,background-color,transform] duration-[var(--motion-duration-base)] ${
          isDragging
            ? 'scale-[1.005] border-[var(--accent-vibrant)] bg-[var(--accent-soft)] text-[var(--text-primary)]'
            : 'border-[var(--border-primary)] text-[var(--text-secondary)] hover:border-[var(--border-active)]'
        }`}
      >
        Drop {SUPPORTED_FILES_DESCRIPTION} here to store privately
      </SpatialSurface>

      {/* Transient upload progress indicator */}
      <AnimatePresence>
        {uploadProgress && (
          <motion.div
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: 'auto' }}
            exit={{ opacity: 0, height: 0 }}
            className="overflow-hidden"
          >
            <div className="space-y-1.5 py-1 text-xs">
              <div className="flex items-center justify-between text-[var(--text-secondary)]">
                <span className="truncate">Storing {uploadProgress.fileName}…</span>
                <span className="font-mono text-[11px] text-[var(--text-muted)]">
                  {uploadProgress.completed}/{uploadProgress.total}
                </span>
              </div>
              <div className="h-[3px] w-full rounded-full bg-[var(--border-subtle)] overflow-hidden">
                <div
                  className="h-full bg-[var(--accent-primary)] transition-[width] duration-[var(--motion-duration-base)]"
                  style={{
                    width: `${Math.round(
                      ((uploadProgress.completed + 0.5) / Math.max(1, uploadProgress.total)) * 100,
                    )}%`,
                  }}
                />
              </div>
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Search, filter & Grid/List view controls */}
      <div className="flex flex-wrap items-center gap-2 border-b border-[var(--border-subtle)] pb-3.5">
        <div className="flex-1 min-w-[200px]">
          <Input
            placeholder="Search library filenames or snippets…"
            aria-label="Search Digital Library"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
        <NativeSelect
          aria-label="Filter by file type"
          value={kindFilter}
          onChange={(e) => setKindFilter(e.target.value as FileKind | 'all')}
          className="w-auto min-w-[140px]"
        >
          <option value="all">All File Types</option>
          <option value="pdf">PDF</option>
          <option value="image">Images</option>
          <option value="markdown">Markdown</option>
          <option value="text">Text</option>
          <option value="other">ZIP Archives &amp; Other</option>
        </NativeSelect>
        <NativeSelect
          aria-label="Filter by collection"
          value={collectionFilter}
          onChange={(e) => setCollectionFilter(e.target.value)}
          className="w-auto min-w-[140px]"
        >
          <option value="all">All Collections</option>
          {collections.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </NativeSelect>
        <div
          role="group"
          aria-label="Library layout"
          className="inline-flex items-center rounded-[var(--radius-sm)] border border-[var(--border-primary)] bg-[var(--bg-subtle)] p-0.5"
        >
          <button
            type="button"
            aria-label="Grid view"
            onClick={() => setViewMode('grid')}
            className={`inline-flex items-center gap-1 rounded-[var(--radius-xs)] px-2 py-1 text-xs cursor-pointer transition-colors ${
              viewMode === 'grid'
                ? 'bg-[var(--bg-elevated)] text-[var(--text-primary)] font-medium shadow-[var(--shadow-sm)]'
                : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
            }`}
          >
            <LayoutGrid className="w-3.5 h-3.5" />
            <span className="hidden sm:inline">Grid</span>
          </button>
          <button
            type="button"
            aria-label="List view"
            onClick={() => setViewMode('list')}
            className={`inline-flex items-center gap-1 rounded-[var(--radius-xs)] px-2 py-1 text-xs cursor-pointer transition-colors ${
              viewMode === 'list'
                ? 'bg-[var(--bg-elevated)] text-[var(--text-primary)] font-medium shadow-[var(--shadow-sm)]'
                : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
            }`}
          >
            <List className="w-3.5 h-3.5" />
            <span className="hidden sm:inline">List</span>
          </button>
        </div>
      </div>

      {visibleFiles.length === 0 ? (
        <MinimalEmptyState
          title={
            snapshot.attachments.filter((a) => !a.deletedAt).length === 0
              ? 'No documents uploaded.'
              : 'No files match your filter'
          }
          description={`Upload ${SUPPORTED_FILES_DESCRIPTION} to store privately.`}
          action={
            <label className="inline-flex h-8.5 items-center gap-1.5 rounded-[var(--radius-sm)] bg-[var(--accent-primary)] px-3 text-[13px] font-medium text-[var(--text-on-accent)] hover:bg-[var(--accent-hover)] cursor-pointer">
              <FileUp className="w-4 h-4" />
              <span>Upload files</span>
              <input
                type="file"
                multiple
                accept={ACCEPTED_FILE_INPUT_ATTR}
                className="sr-only"
                onChange={(e) => void handleUploadFiles(e.target.files)}
              />
            </label>
          }
        />
      ) : viewMode === 'grid' ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4">
          {visibleFiles.map((att) => {
            const isPdf = att.fileKind === 'pdf';
            const isZip = att.mimeType.includes('zip') || att.name.toLowerCase().endsWith('.zip');
            const progressPct = att.readingProgressPct ?? 0;

            return (
              <SpatialSurface
                key={att.id}
                level="workspace"
                spotlight
                interactive
                className="flex flex-col justify-between p-4 gap-4"
              >
                {/* Cover Header / Spatial Spine */}
                <div className="space-y-3">
                  <div className="flex items-start justify-between gap-2">
                    <div
                      className={`flex h-11 w-9 shrink-0 items-center justify-center rounded-[var(--radius-xs)] border ${
                        isPdf
                          ? 'border-[rgba(248,113,113,0.34)] bg-[var(--status-error-soft)] text-[var(--status-error)]'
                          : att.fileKind === 'image'
                            ? 'border-[rgba(103,232,249,0.34)] bg-[var(--status-info-soft)] text-[var(--status-info)]'
                            : isZip
                              ? 'border-[rgba(251,191,36,0.34)] bg-[var(--status-warning-soft)] text-[var(--status-warning)]'
                              : 'border-[var(--accent-border)] bg-[var(--accent-soft)] text-[var(--accent-starlight)]'
                      }`}
                    >
                      {isPdf ? (
                        <FileText className="w-4 h-4" />
                      ) : att.fileKind === 'image' ? (
                        <ImageIcon className="w-4 h-4" />
                      ) : isZip ? (
                        <Archive className="w-4 h-4" />
                      ) : (
                        <File className="w-4 h-4" />
                      )}
                    </div>
                    <div className="flex items-center gap-1">
                      <Badge variant={isZip ? 'warning' : isPdf ? 'accent' : 'neutral'}>
                        {isZip ? 'ZIP ARCHIVE' : att.fileKind.toUpperCase()}
                      </Badge>
                      <button
                        type="button"
                        aria-label={`Favorite ${att.name}`}
                        onClick={() =>
                          updateAttachment.mutate({ id: att.id, patch: { favorite: !att.favorite } })
                        }
                        className="p-1 rounded-[var(--radius-xs)] hover:bg-[var(--bg-hover)] cursor-pointer"
                      >
                        <Star
                          className={`w-3.5 h-3.5 ${
                            att.favorite
                              ? 'fill-[var(--status-warning)] text-[var(--status-warning)]'
                              : 'text-[var(--text-muted)]'
                          }`}
                        />
                      </button>
                    </div>
                  </div>

                  <div className="space-y-1">
                    <h3
                      className="text-[14px] font-semibold text-[var(--text-primary)] line-clamp-2 break-words leading-snug"
                      title={att.name}
                    >
                      {att.name}
                    </h3>
                    <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[11px] font-mono text-[var(--text-muted)]">
                      <span>{formatBytes(att.sizeBytes)}</span>
                      <span>·</span>
                      <span>{formatTimestamp(att.createdAt, tz, df)}</span>
                    </div>
                  </div>

                  {isPdf && (
                    <div className="space-y-1 pt-1">
                      <div className="flex items-center justify-between text-[11px] font-mono text-[var(--text-secondary)]">
                        <span>Reading progress</span>
                        <span className="text-[var(--accent-starlight)]">
                          p.{att.lastReadPage ?? 1}
                          {att.totalPages ? `/${att.totalPages}` : ''} · {progressPct}%
                        </span>
                      </div>
                      <div className="h-1.5 w-full rounded-full bg-[var(--bg-subtle)] overflow-hidden">
                        <div
                          className="h-full bg-[var(--accent-vibrant)] transition-[width] duration-200"
                          style={{ width: `${progressPct}%` }}
                        />
                      </div>
                    </div>
                  )}
                </div>

                {/* Card Controls */}
                <div className="flex items-center justify-between gap-1.5 pt-3 border-t border-[var(--border-subtle)]/80">
                  <Button
                    size="xs"
                    variant={isPdf ? 'primary' : 'secondary'}
                    icon={<Eye className="w-3.5 h-3.5" />}
                    onClick={() => void openPreview(att)}
                  >
                    {isPdf
                      ? 'Read PDF'
                      : att.fileKind === 'image' ||
                          att.fileKind === 'markdown' ||
                          att.fileKind === 'text'
                        ? 'Preview'
                        : 'Details'}
                  </Button>

                  <ContextualActions
                    primary={
                      <Button
                        size="xs"
                        variant="ghost"
                        aria-label={`Download ${att.name}`}
                        icon={<Download className="w-3.5 h-3.5" />}
                        onClick={() => void handleDownload(att)}
                      />
                    }
                    menuLabel={`File options for ${att.name}`}
                    overflow={[
                      {
                        label: 'Rename',
                        icon: <Edit2 className="w-3.5 h-3.5" />,
                        onSelect: () => {
                          setRenamingAttachment(att);
                          setRenameDraft(att.name);
                        },
                      },
                      {
                        label: 'Inspect Metadata',
                        onSelect: () => inspectItem({ type: 'attachment', id: att.id }),
                      },
                      {
                        label: 'Move to Trash',
                        danger: true,
                        icon: <Trash2 className="w-3.5 h-3.5" />,
                        onSelect: () => {
                          void (async () => {
                            await deleteAttachment.mutateAsync(att.id);
                            pushToast({
                              title: `Moved "${att.name}" to Trash`,
                              variant: 'info',
                              actionLabel: 'Undo',
                              onAction: () => restoreAttachment.mutate(att.id),
                            });
                          })();
                        },
                      },
                    ]}
                  />
                </div>
              </SpatialSurface>
            );
          })}
        </div>
      ) : (
        <SpatialSurface level="workspace" className="p-3 sm:p-4 divide-y divide-[var(--border-subtle)]">
          {visibleFiles.map((att) => (
            <ItemRow
              key={att.id}
              actions={
                <div className="flex items-center gap-1.5 shrink-0">
                  <Button
                    size="xs"
                    variant="ghost"
                    icon={<Eye className="w-3.5 h-3.5" />}
                    onClick={() => void openPreview(att)}
                  >
                    {att.fileKind === 'pdf'
                      ? 'Read PDF'
                      : att.fileKind === 'image' ||
                          att.fileKind === 'markdown' ||
                          att.fileKind === 'text'
                        ? 'Preview'
                        : 'Details'}
                  </Button>
                  <button
                    type="button"
                    aria-label={`Favorite ${att.name}`}
                    onClick={() =>
                      updateAttachment.mutate({ id: att.id, patch: { favorite: !att.favorite } })
                    }
                    className="p-1 rounded hover:bg-[var(--bg-hover)] cursor-pointer"
                  >
                    <Star
                      className={`w-3.5 h-3.5 ${
                        att.favorite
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
                        aria-label={`Download ${att.name}`}
                        icon={<Download className="w-3.5 h-3.5" />}
                        onClick={() => void handleDownload(att)}
                      />
                    }
                    menuLabel={`File options for ${att.name}`}
                    overflow={[
                      {
                        label: 'Rename',
                        icon: <Edit2 className="w-3.5 h-3.5" />,
                        onSelect: () => {
                          setRenamingAttachment(att);
                          setRenameDraft(att.name);
                        },
                      },
                      {
                        label: 'Inspect Metadata',
                        onSelect: () => inspectItem({ type: 'attachment', id: att.id }),
                      },
                      {
                        label: 'Move to Trash',
                        danger: true,
                        icon: <Trash2 className="w-3.5 h-3.5" />,
                        onSelect: () => {
                          void (async () => {
                            await deleteAttachment.mutateAsync(att.id);
                            pushToast({
                              title: `Moved "${att.name}" to Trash`,
                              variant: 'info',
                              actionLabel: 'Undo',
                              onAction: () => restoreAttachment.mutate(att.id),
                            });
                          })();
                        },
                      },
                    ]}
                  />
                </div>
              }
            >
              <div className="flex items-start gap-3 min-w-0">
                <div className="pt-0.5 shrink-0">
                  {att.fileKind === 'pdf' ? (
                    <FileText className="w-4 h-4 text-[var(--status-error)]" />
                  ) : att.fileKind === 'image' ? (
                    <ImageIcon className="w-4 h-4 text-[var(--status-info)]" />
                  ) : (
                    <File className="w-4 h-4 text-[var(--accent-primary)]" />
                  )}
                </div>
                <div className="min-w-0 space-y-0.5">
                  <h3 className="text-[14px] font-medium text-[var(--text-primary)] truncate">
                    {att.name}
                  </h3>
                  <div className="flex flex-wrap items-center gap-2 text-[11.5px] text-[var(--text-muted)]">
                    <span className="uppercase tracking-wide font-medium">{att.fileKind}</span>
                    <span>·</span>
                    <span className="font-mono">{formatBytes(att.sizeBytes)}</span>
                    {att.totalPages && (
                      <>
                        <span>·</span>
                        <span className="text-[var(--accent-primary)] font-mono">
                          p.{att.lastReadPage ?? 1}/{att.totalPages} ({att.readingProgressPct ?? 0}%)
                        </span>
                      </>
                    )}
                    <span>·</span>
                    <span>Added {formatTimestamp(att.createdAt, tz, df)}</span>
                  </div>
                </div>
              </div>
            </ItemRow>
          ))}
        </SpatialSurface>
      )}

      {/* Lazy PDF.js Viewer Modal */}
      {activeAttachment && activeAttachment.fileKind === 'pdf' && (
        <Suspense fallback={<Skeleton className="h-64 w-full" />}>
          <LazyPdfViewerModal
            attachment={activeAttachment}
            blob={activeBlob}
            contentUrl={serverMode ? attachmentUrl(activeAttachment.id, 'content') : undefined}
            downloadUrl={serverMode ? attachmentUrl(activeAttachment.id, 'download') : undefined}
            open={pdfModalOpen}
            onOpenChange={(val) => {
              setPdfModalOpen(val);
              if (!val) setActiveBlob(null);
            }}
          />
        </Suspense>
      )}

      {/* Image / Text / Metadata Preview Modal */}
      {activeAttachment && activeAttachment.fileKind !== 'pdf' && (
        <Dialog
          open={genericPreviewOpen}
          onOpenChange={(val) => {
            setGenericPreviewOpen(val);
            if (!val && activeObjectUrl) {
              URL.revokeObjectURL(activeObjectUrl);
              setActiveObjectUrl(null);
            }
          }}
          title={activeAttachment.name}
          description={`${activeAttachment.mimeType} · ${formatBytes(activeAttachment.sizeBytes)}`}
          maxWidth="lg"
        >
          <div className="space-y-3">
            {activeAttachment.fileKind === 'image' && activeObjectUrl ? (
              <div className="flex justify-center rounded-[6px] border border-[var(--border-primary)] bg-[var(--bg-app)] p-3">
                <img
                  src={activeObjectUrl}
                  alt={activeAttachment.name}
                  className="max-h-[60vh] object-contain"
                />
              </div>
            ) : activeAttachment.fileKind === 'markdown' || activeAttachment.fileKind === 'text' ? (
              <pre className="rounded-[6px] border border-[var(--border-primary)] bg-[var(--bg-app)] p-3 text-xs font-mono whitespace-pre-wrap overflow-auto max-h-[55vh] text-[var(--text-primary)]">
                {activeTextContent}
              </pre>
            ) : (
              <div className="rounded-[6px] border border-[var(--border-primary)] bg-[var(--bg-subtle)] p-4 space-y-2 text-xs">
                <p className="font-medium text-[var(--text-primary)]">
                  Inline preview is not available for .{activeAttachment.originalName.split('.').pop()} files in the browser.
                </p>
                <p className="text-[var(--text-secondary)]">
                  Original binary preserved in {serverMode ? 'the private vault' : 'IndexedDB'} ({formatBytes(activeAttachment.sizeBytes)}, SHA-256:{' '}
                  <span className="font-mono">{activeAttachment.contentHash.slice(0, 16)}…</span>).
                </p>
              </div>
            )}

            <div className="flex justify-end">
              <Button
                variant="primary"
                size="sm"
                icon={<Download className="w-3.5 h-3.5" />}
                onClick={() => void handleDownload(activeAttachment)}
              >
                Download Original File
              </Button>
            </div>
          </div>
        </Dialog>
      )}

      {/* Rename Modal */}
      <Dialog
        open={Boolean(renamingAttachment)}
        onOpenChange={(val) => !val && setRenamingAttachment(null)}
        title="Rename File"
        maxWidth="sm"
      >
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (!renamingAttachment || !renameDraft.trim()) return;
            await updateAttachment.mutateAsync({
              id: renamingAttachment.id,
              patch: { name: renameDraft.trim() },
            });
            setRenamingAttachment(null);
            pushToast({ title: 'File renamed', variant: 'success' });
          }}
          className="space-y-3"
        >
          <Input
            label="Display Name"
            value={renameDraft}
            onChange={(e) => setRenameDraft(e.target.value)}
            autoFocus
          />
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setRenamingAttachment(null)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary">
              Save
            </Button>
          </div>
        </form>
      </Dialog>
    </div>
  );
}
