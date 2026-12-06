import { lazy, Suspense, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  Download,
  Edit2,
  Eye,
  File,
  FileText,
  FileUp,
  Image as ImageIcon,
  Library,
  Star,
  Trash2,
} from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { Dialog } from '@/components/ui/Dialog';
import { EmptyState, Skeleton } from '@/components/ui/Feedback';
import { Input, NativeSelect } from '@/components/ui/Input';
import {
  useWorkspaceMutation,
  useWorkspacePreferences,
  useWorkspaceSnapshot,
} from '@/hooks/useWorkspaceData';
import { MAX_PROTOTYPE_FILE_BYTES, workspaceService } from '@/services/mock/mockWorkspaceService';
import { useUIStore } from '@/stores/useUIStore';
import type { Attachment, FileKind } from '@/types/domain';
import { formatTimestamp } from '@/utils/dates';
import { triggerBlobDownload } from '@/utils/export';
import { formatBytes } from '@/utils/hash';

const LazyPdfViewerModal = lazy(() =>
  import('./PdfViewerModal').then((m) => ({ default: m.PdfViewerModal })),
);

export function DigitalLibraryPage() {
  const [searchParams] = useSearchParams();
  const { data: snapshot } = useWorkspaceSnapshot();
  const { data: prefs } = useWorkspacePreferences();
  const pushToast = useUIStore((s) => s.pushToast);
  const inspectItem = useUIStore((s) => s.inspectItem);

  const [search, setSearch] = useState('');
  const [kindFilter, setKindFilter] = useState<FileKind | 'all'>('all');
  const [collectionFilter, setCollectionFilter] = useState<string>('all');
  const [isDragging, setIsDragging] = useState(false);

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
    for (const file of Array.from(files)) {
      if (file.size > MAX_PROTOTYPE_FILE_BYTES) {
        pushToast({
          title: 'File exceeds prototype limit',
          description: `"${file.name}" is larger than 50 MB.`,
          variant: 'error',
        });
        continue;
      }
      try {
        const res = await uploadFile.mutateAsync(file);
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
  };

  const openPreview = async (att: Attachment) => {
    const blob = await workspaceService.getAttachmentBlob(att.id);
    if (!blob) {
      pushToast({
        title: 'File binary unavailable',
        description: 'The IndexedDB blob for this entry could not be found.',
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
    <div className="space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-[var(--border-subtle)] pb-3">
        <div>
          <h1 className="text-[24px] font-semibold text-[var(--text-primary)] flex items-center gap-2">
            <Library className="w-5 h-5 text-[var(--accent-primary)]" />
            Digital Library
          </h1>
          <p className="text-xs text-[var(--text-secondary)]">
            Locally persisted PDFs, images, Markdown docs, and attachments stored in browser IndexedDB.
          </p>
        </div>

        <label className="inline-flex h-8.5 items-center gap-1.5 rounded-[6px] bg-[var(--accent-primary)] px-3 text-[13px] font-medium text-[var(--text-on-accent)] hover:bg-[var(--accent-hover)] cursor-pointer">
          <FileUp className="w-4 h-4" />
          <span>Upload Files</span>
          <input
            type="file"
            multiple
            className="sr-only"
            onChange={(e) => void handleUploadFiles(e.target.files)}
          />
        </label>
      </div>

      {/* Browser storage notice */}
      <div className="rounded-[6px] border border-[var(--border-primary)] bg-[var(--bg-subtle)] px-3 py-2 text-xs text-[var(--text-secondary)] flex flex-wrap items-center justify-between gap-2">
        <span>
          Prototype storage: files remain available across reloads on this browser origin (50 MB max per file). Not durable cloud storage — export a ZIP backup regularly.
        </span>
        <span className="font-mono text-[var(--text-primary)]">
          {visibleFiles.length} file(s) · {formatBytes(totalBytes)}
        </span>
      </div>

      {/* Drag and drop zone */}
      <div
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
        className={`rounded-[8px] border border-dashed px-4 py-5 text-center text-xs transition-colors ${
          isDragging
            ? 'border-[var(--accent-primary)] bg-[var(--accent-soft)] text-[var(--text-primary)]'
            : 'border-[var(--border-primary)] bg-[var(--bg-surface)] text-[var(--text-secondary)]'
        }`}
      >
        Drag and drop PDFs, images, Markdown, Word, or spreadsheet files here to store in IndexedDB
      </div>

      {/* Search and filter controls */}
      <div className="flex flex-wrap items-center gap-2">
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
        >
          <option value="all">All File Types</option>
          <option value="pdf">PDF</option>
          <option value="image">Images</option>
          <option value="markdown">Markdown</option>
          <option value="text">Text</option>
          <option value="doc">Word Docs</option>
          <option value="presentation">Presentations</option>
          <option value="spreadsheet">Spreadsheets</option>
        </NativeSelect>
        <NativeSelect
          aria-label="Filter by collection"
          value={collectionFilter}
          onChange={(e) => setCollectionFilter(e.target.value)}
        >
          <option value="all">All Collections</option>
          {collections.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </NativeSelect>
      </div>

      {visibleFiles.length === 0 ? (
        <EmptyState
          icon={<Library className="w-5 h-5" />}
          title={
            snapshot.attachments.filter((a) => !a.deletedAt).length === 0
              ? 'No documents uploaded.'
              : 'No files match your filter'
          }
          description="Upload PDFs, images, Markdown files, or documents to store and inspect them locally."
          action={
            <label className="inline-flex h-8.5 items-center gap-1.5 rounded-[6px] bg-[var(--accent-primary)] px-3 text-[13px] font-medium text-[var(--text-on-accent)] hover:bg-[var(--accent-hover)] cursor-pointer">
              <FileUp className="w-4 h-4" />
              <span>Upload files</span>
              <input
                type="file"
                multiple
                className="sr-only"
                onChange={(e) => void handleUploadFiles(e.target.files)}
              />
            </label>
          }
        />
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
          {visibleFiles.map((att) => (
            <Card key={att.id} padding="sm" className="flex flex-col justify-between gap-3">
              <div className="space-y-2">
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-2 min-w-0">
                    {att.fileKind === 'pdf' ? (
                      <FileText className="w-4 h-4 text-[var(--status-error)] shrink-0" />
                    ) : att.fileKind === 'image' ? (
                      <ImageIcon className="w-4 h-4 text-[var(--status-info)] shrink-0" />
                    ) : (
                      <File className="w-4 h-4 text-[var(--accent-primary)] shrink-0" />
                    )}
                    <h3 className="text-[13.5px] font-medium text-[var(--text-primary)] truncate">
                      {att.name}
                    </h3>
                  </div>
                  <button
                    type="button"
                    aria-label={`Favorite ${att.name}`}
                    onClick={() =>
                      updateAttachment.mutate({ id: att.id, patch: { favorite: !att.favorite } })
                    }
                    className="p-0.5 cursor-pointer"
                  >
                    <Star
                      className={`w-4 h-4 ${
                        att.favorite
                          ? 'fill-[var(--status-warning)] text-[var(--status-warning)]'
                          : 'text-[var(--text-muted)]'
                      }`}
                    />
                  </button>
                </div>

                <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                  <Badge variant="neutral">{att.fileKind.toUpperCase()}</Badge>
                  <span className="font-mono text-[var(--text-muted)]">
                    {formatBytes(att.sizeBytes)}
                  </span>
                  {att.totalPages && (
                    <Badge variant="accent">
                      p.{att.lastReadPage ?? 1}/{att.totalPages} ({att.readingProgressPct ?? 0}%)
                    </Badge>
                  )}
                </div>

                <div className="text-[11px] text-[var(--text-muted)]">
                  Added {formatTimestamp(att.createdAt, tz, df)}
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-1.5 pt-2 border-t border-[var(--border-subtle)]">
                <div className="flex items-center gap-1">
                  <Button
                    size="xs"
                    variant="secondary"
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
                  <Button
                    size="xs"
                    variant="ghost"
                    aria-label={`Download ${att.name}`}
                    icon={<Download className="w-3.5 h-3.5" />}
                    onClick={() => void handleDownload(att)}
                  />
                </div>

                <div className="flex items-center gap-1">
                  <Button
                    size="xs"
                    variant="ghost"
                    aria-label={`Rename ${att.name}`}
                    icon={<Edit2 className="w-3.5 h-3.5" />}
                    onClick={() => {
                      setRenamingAttachment(att);
                      setRenameDraft(att.name);
                    }}
                  />
                  <Button
                    size="xs"
                    variant="ghost"
                    onClick={() => inspectItem({ type: 'attachment', id: att.id })}
                  >
                    Inspect
                  </Button>
                  <Button
                    size="xs"
                    variant="ghost"
                    aria-label={`Delete ${att.name}`}
                    icon={<Trash2 className="w-3.5 h-3.5 text-[var(--status-error)]" />}
                    onClick={async () => {
                      await deleteAttachment.mutateAsync(att.id);
                      pushToast({
                        title: `Moved "${att.name}" to Trash`,
                        variant: 'info',
                        actionLabel: 'Undo',
                        onAction: () => restoreAttachment.mutate(att.id),
                      });
                    }}
                  />
                </div>
              </div>
            </Card>
          ))}
        </div>
      )}

      {/* Lazy PDF.js Viewer Modal */}
      {activeAttachment && activeAttachment.fileKind === 'pdf' && (
        <Suspense fallback={<Skeleton className="h-64 w-full" />}>
          <LazyPdfViewerModal
            attachment={activeAttachment}
            blob={activeBlob}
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
                  Original binary preserved in IndexedDB ({formatBytes(activeAttachment.sizeBytes)}, SHA-256:{' '}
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
