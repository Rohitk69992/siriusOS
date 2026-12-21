import { useEffect, useRef, useState } from 'react';
import * as pdfjsLib from 'pdfjs-dist';
import pdfWorkerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url';
import {
  AlertCircle,
  ChevronLeft,
  ChevronRight,
  Download,
  Maximize2,
  Minimize2,
  Search,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import { Button } from '@/components/ui/Button';
import { Dialog } from '@/components/ui/Dialog';
import { useWorkspaceMutation } from '@/hooks/useWorkspaceData';
import { workspaceService } from '@/services/workspace';
import type { Attachment } from '@/types/domain';
import { triggerBlobDownload } from '@/utils/export';
import { blobToArrayBuffer } from '@/utils/hash';

pdfjsLib.GlobalWorkerOptions.workerSrc = pdfWorkerUrl;

export function PdfViewerModal({
  attachment,
  blob,
  contentUrl,
  downloadUrl,
  onReadingProgress,
  open,
  onOpenChange,
}: {
  attachment: Attachment;
  blob: Blob | null;
  contentUrl?: string | null;
  downloadUrl?: string | null;
  onReadingProgress?: (patch: {
    lastReadPage: number;
    totalPages: number;
    readingProgressPct: number;
    lastOpenedAt: string;
  }) => void;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const containerRef = useRef<HTMLDivElement | null>(null);

  const [pdfDoc, setPdfDoc] = useState<pdfjsLib.PDFDocumentProxy | null>(null);
  const [pageNumber, setPageNumber] = useState(attachment.lastReadPage ?? 1);
  const [numPages, setNumPages] = useState(attachment.totalPages ?? 1);
  const [scale, setScale] = useState(1.25);
  const [fitWidth, setFitWidth] = useState(false);
  const [fullScreen, setFullScreen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pageText, setPageText] = useState('');
  const [searchQuery, setSearchQuery] = useState('');
  const [searchMatches, setSearchMatches] = useState<number[]>([]);
  const [noExtractableText, setNoExtractableText] = useState(false);

  const updateAttachment = useWorkspaceMutation(
    ({ id, patch }: { id: string; patch: Partial<Attachment> }) =>
      workspaceService.updateAttachment(id, patch),
  );

  // Load PDF document from local IndexedDB Blob or authenticated HTTP Range endpoint
  useEffect(() => {
    if (!open || (!blob && !contentUrl)) return;
    let cancelled = false;
    let task: pdfjsLib.PDFDocumentLoadingTask | undefined;

    setLoading(true);
    setError(null);
    setSearchMatches([]);
    setNoExtractableText(false);

    const openTask = async (): Promise<pdfjsLib.PDFDocumentProxy | undefined> => {
      if (contentUrl) {
        if (cancelled) return undefined;
        task = pdfjsLib.getDocument({
          url: contentUrl,
          withCredentials: true,
          enableXfa: false,
          useWorkerFetch: false,
          disableAutoFetch: true,
          disableStream: true,
          rangeChunkSize: 65536,
          maxImageSize: 16 * 1024 * 1024,
          stopAtErrors: true,
        });
        return task.promise;
      }
      if (!blob) return undefined;
      const buf = await blobToArrayBuffer(blob);
      if (cancelled) return undefined;
      task = pdfjsLib.getDocument({
        data: new Uint8Array(buf),
        enableXfa: false,
        useWorkerFetch: false,
        maxImageSize: 16 * 1024 * 1024,
        stopAtErrors: true,
      });
      return task.promise;
    };

    openTask()
      .then(async (doc) => {
        if (cancelled || !doc) return;
        setPdfDoc(doc);
        setNumPages(doc.numPages);
        const startPage = Math.min(Math.max(1, attachment.lastReadPage ?? 1), doc.numPages);
        setPageNumber(startPage);

        // Quick scan for extractable text across first 3 pages
        let totalChars = 0;
        const scanLimit = Math.min(3, doc.numPages);
        for (let p = 1; p <= scanLimit; p += 1) {
          const page = await doc.getPage(p);
          const content = await page.getTextContent();
          totalChars += content.items.reduce(
            (acc, item) => acc + ('str' in item ? item.str.trim().length : 0),
            0,
          );
        }
        if (!cancelled) {
          setNoExtractableText(totalChars === 0);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : 'Unable to parse PDF document.');
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
      void task?.destroy();
      setPdfDoc(null);
    };
  }, [open, blob, contentUrl, attachment.id]);

  // Render active page to canvas and persist reading progress
  useEffect(() => {
    if (!pdfDoc || !canvasRef.current) return;
    let cancelled = false;
    let renderTask: pdfjsLib.RenderTask | null = null;

    pdfDoc
      .getPage(pageNumber)
      .then(async (page) => {
        if (cancelled || !canvasRef.current) return;
        const baseViewport = page.getViewport({ scale: 1 });
        let effectiveScale = scale;
        if (fitWidth && containerRef.current) {
          const availWidth = Math.max(320, containerRef.current.clientWidth - 36);
          effectiveScale = availWidth / baseViewport.width;
        }
        const viewport = page.getViewport({ scale: effectiveScale });
        const canvas = canvasRef.current;
        const context = canvas.getContext('2d');
        if (!context) return;
        canvas.width = Math.floor(viewport.width);
        canvas.height = Math.floor(viewport.height);

        renderTask = page.render({ canvasContext: context, viewport, canvas });
        await renderTask.promise;

        const textContent = await page.getTextContent();
        if (!cancelled) {
          const text = textContent.items
            .map((item) => ('str' in item ? item.str : ''))
            .join(' ')
            .trim();
          setPageText(text);
          const pct = Math.round((pageNumber / pdfDoc.numPages) * 100);
          const progressPatch = {
            lastReadPage: pageNumber,
            totalPages: pdfDoc.numPages,
            readingProgressPct: pct,
            lastOpenedAt: new Date().toISOString(),
          };
          if (onReadingProgress) {
            onReadingProgress(progressPatch);
          } else {
            updateAttachment.mutate({
              id: attachment.id,
              patch: progressPatch,
            });
          }
        }
      })
      .catch(() => {
        // Ignore cancelled render errors on rapid page turns
      });

    return () => {
      cancelled = true;
      if (renderTask) renderTask.cancel();
    };
  }, [pdfDoc, pageNumber, scale, fitWidth]);

  const handleSearchPdf = async () => {
    if (!pdfDoc || !searchQuery.trim()) {
      setSearchMatches([]);
      return;
    }
    const q = searchQuery.trim().toLowerCase();
    const matches: number[] = [];
    for (let p = 1; p <= pdfDoc.numPages; p += 1) {
      const page = await pdfDoc.getPage(p);
      const tc = await page.getTextContent();
      const text = tc.items.map((it) => ('str' in it ? it.str : '')).join(' ').toLowerCase();
      if (text.includes(q)) matches.push(p);
    }
    setSearchMatches(matches);
    if (matches.length > 0) setPageNumber(matches[0]);
  };

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={attachment.name}
      description={`Local PDF Viewer · Page ${pageNumber} of ${numPages} (${Math.round(
        (pageNumber / Math.max(1, numPages)) * 100,
      )}%)`}
      maxWidth={fullScreen ? 'full' : 'xl'}
    >
      <div className="space-y-3">
        {/* Progress ribbon */}
        <div className="h-1 w-full rounded-full bg-[var(--bg-subtle)] overflow-hidden">
          <div
            className="h-full bg-[var(--accent-vibrant)] transition-[width] duration-200"
            style={{
              width: `${Math.round((pageNumber / Math.max(1, numPages)) * 100)}%`,
            }}
          />
        </div>

        {/* Celestial Reader Toolbar */}
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--radius-sm)] border border-[var(--border-primary)] bg-[var(--bg-elevated)] p-2 shadow-[var(--shadow-sm)]">
          <div className="flex items-center gap-1.5">
            <Button
              size="xs"
              variant="secondary"
              disabled={pageNumber <= 1}
              aria-label="Previous page"
              icon={<ChevronLeft className="w-3.5 h-3.5" />}
              onClick={() => setPageNumber((p) => Math.max(1, p - 1))}
            >
              Prev
            </Button>
            <span className="font-mono text-xs px-2 text-[var(--text-primary)]">
              {pageNumber} / {numPages}
            </span>
            <Button
              size="xs"
              variant="secondary"
              disabled={pageNumber >= numPages}
              aria-label="Next page"
              icon={<ChevronRight className="w-3.5 h-3.5" />}
              onClick={() => setPageNumber((p) => Math.min(numPages, p + 1))}
            >
              Next
            </Button>
          </div>

          <div className="flex items-center gap-1.5">
            <Button
              size="xs"
              variant="ghost"
              aria-label="Zoom out PDF"
              icon={<ZoomOut className="w-3.5 h-3.5" />}
              onClick={() => {
                setFitWidth(false);
                setScale((s) => Math.max(0.6, Number((s - 0.2).toFixed(2))));
              }}
            />
            <span className="font-mono text-xs text-[var(--text-secondary)]">
              {fitWidth ? 'Fit' : `${Math.round(scale * 100)}%`}
            </span>
            <Button
              size="xs"
              variant="ghost"
              aria-label="Zoom in PDF"
              icon={<ZoomIn className="w-3.5 h-3.5" />}
              onClick={() => {
                setFitWidth(false);
                setScale((s) => Math.min(2.6, Number((s + 0.2).toFixed(2))));
              }}
            />
            <Button
              size="xs"
              variant={fitWidth ? 'primary' : 'secondary'}
              onClick={() => setFitWidth((v) => !v)}
            >
              Fit Width
            </Button>
          </div>

          <div className="flex items-center gap-1.5">
            <div className="flex items-center gap-1">
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') void handleSearchPdf();
                }}
                placeholder="Find in PDF…"
                aria-label="Search extracted PDF text"
                className="h-7 w-32 sm:w-40 rounded-[5px] border border-[var(--border-primary)] bg-[var(--bg-app)] px-2 text-xs text-[var(--text-primary)]"
              />
              <Button
                size="xs"
                variant="secondary"
                icon={<Search className="w-3 h-3" />}
                onClick={() => void handleSearchPdf()}
              >
                Find
              </Button>
            </div>
            {(blob || downloadUrl) && (
              <Button
                size="xs"
                variant="secondary"
                icon={<Download className="w-3.5 h-3.5" />}
                onClick={() => {
                  if (blob) {
                    triggerBlobDownload(attachment.originalName || attachment.name, blob);
                    return;
                  }
                  if (downloadUrl) {
                    void fetch(downloadUrl, { credentials: 'include' })
                      .then(async (res) => {
                        if (!res.ok) throw new Error('Download failed.');
                        const dlBlob = await res.blob();
                        triggerBlobDownload(attachment.originalName || attachment.name, dlBlob);
                      })
                      .catch((err) => {
                        setError(err instanceof Error ? err.message : 'Unable to download document.');
                      });
                  }
                }}
              >
                Download
              </Button>
            )}
            <Button
              size="xs"
              variant="ghost"
              aria-label="Toggle PDF fullscreen"
              icon={fullScreen ? <Minimize2 className="w-3.5 h-3.5" /> : <Maximize2 className="w-3.5 h-3.5" />}
              onClick={() => setFullScreen((v) => !v)}
            />
          </div>
        </div>

        {searchMatches.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5 text-xs text-[var(--text-secondary)]">
            <span>Found on pages:</span>
            {searchMatches.map((p) => (
              <button
                key={p}
                type="button"
                onClick={() => setPageNumber(p)}
                className={`rounded px-1.5 py-0.5 font-mono cursor-pointer ${
                  p === pageNumber
                    ? 'bg-[var(--accent-primary)] text-[var(--text-on-accent)]'
                    : 'bg-[var(--bg-elevated)] hover:bg-[var(--bg-hover)]'
                }`}
              >
                p.{p}
              </button>
            ))}
          </div>
        )}

        {noExtractableText && (
          <div className="flex items-center gap-2 rounded-[6px] border border-[var(--border-primary)] bg-[var(--status-warning-soft)] px-3 py-2 text-xs text-[var(--status-warning)]">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>
              No extractable text layer detected (likely a scanned PDF). Page rendering works,
              while OCR text extraction is deferred to a future phase.
            </span>
          </div>
        )}

        {error ? (
          <div role="alert" className="rounded-[6px] border border-[var(--status-error)] bg-[var(--status-error-soft)] p-4 text-xs text-[var(--status-error)]">
            {error}
          </div>
        ) : (
          <div
            ref={containerRef}
            className={`flex flex-col items-center justify-center rounded-[var(--radius-md)] border border-[var(--border-primary)] bg-[var(--bg-app)] p-4 sm:p-6 overflow-auto ${
              fullScreen ? 'max-h-[76vh]' : 'max-h-[62vh]'
            }`}
          >
            {loading ? (
              <p className="text-xs text-[var(--text-muted)] py-10">Rendering PDF document…</p>
            ) : (
              <canvas ref={canvasRef} className="shadow-[var(--shadow-sm)] bg-white max-w-full" />
            )}
          </div>
        )}

        {pageText && (
          <details className="rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-3 py-2 text-xs">
            <summary className="cursor-pointer font-medium text-[var(--text-secondary)]">
              Extracted Page {pageNumber} Text ({pageText.length} chars)
            </summary>
            <p className="mt-2 whitespace-pre-wrap text-[var(--text-secondary)] max-h-32 overflow-y-auto font-mono text-[11px]">
              {pageText}
            </p>
          </details>
        )}
      </div>
    </Dialog>
  );
}
