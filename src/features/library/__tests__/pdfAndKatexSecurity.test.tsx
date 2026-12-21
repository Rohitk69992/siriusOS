import { describe, expect, it, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import katex from 'katex';
import { Providers } from '@/app/Providers';
import { sanitizeRichHtml } from '@/utils/sanitize';
import { buildSamplePdfBytes } from '@/test/samplePdf';
import type { Attachment } from '@/types/domain';

const mockGetDocument = vi.fn();

vi.mock('pdfjs-dist', () => ({
  GlobalWorkerOptions: { workerSrc: '' },
  getDocument: (...args: unknown[]) => mockGetDocument(...args),
}));

vi.mock('pdfjs-dist/build/pdf.worker.min.mjs?url', () => ({
  default: '/mock-pdf-worker.mjs',
}));

import { PdfViewerModal } from '@/features/library/PdfViewerModal';

const SAMPLE_ATTACHMENT: Attachment = {
  id: '00000000-0000-0000-0000-000000000099',
  name: 'Architecture Spec',
  originalName: 'arch-spec.pdf',
  mimeType: 'application/pdf',
  sizeBytes: 4096,
  fileKind: 'pdf',
  contentHash: 'a'.repeat(64),
  collectionId: null,
  tagIds: [],
  lastReadPage: 1,
  totalPages: 2,
  readingProgressPct: 50,
  favorite: false,
  createdAt: '2026-12-08T00:00:00Z',
  updatedAt: '2026-12-08T00:00:00Z',
};

describe('KaTeX 0.18.2+ & PDF.js 6.5.438+ Security & Rendering Regression', () => {
  beforeEach(() => {
    mockGetDocument.mockReset();
    HTMLCanvasElement.prototype.getContext = vi.fn(() => ({
      fillRect: vi.fn(),
      clearRect: vi.fn(),
      getImageData: vi.fn(() => ({ data: new Uint8ClampedArray(16) })),
      putImageData: vi.fn(),
      createImageData: vi.fn(() => []),
      setTransform: vi.fn(),
      drawImage: vi.fn(),
      save: vi.fn(),
      restore: vi.fn(),
      beginPath: vi.fn(),
      moveTo: vi.fn(),
      lineTo: vi.fn(),
      closePath: vi.fn(),
      stroke: vi.fn(),
      translate: vi.fn(),
      scale: vi.fn(),
      rotate: vi.fn(),
      arc: vi.fn(),
      fill: vi.fn(),
      measureText: vi.fn(() => ({ width: 10 })),
      transform: vi.fn(),
      rect: vi.fn(),
      clip: vi.fn(),
    })) as unknown as typeof HTMLCanvasElement.prototype.getContext;
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('renders inline and block KaTeX equations safely with trust=false and preserves sanitization', () => {
    const inlineHtml = katex.renderToString('E = mc^2', {
      displayMode: false,
      throwOnError: false,
      trust: false,
      maxExpand: 1000,
      maxSize: 20,
    });
    const blockHtml = katex.renderToString('\\nabla_{\\theta}\\mathcal{L}(\\theta)', {
      displayMode: true,
      throwOnError: false,
      trust: false,
      maxExpand: 1000,
      maxSize: 20,
    });

    expect(inlineHtml).toContain('class="katex"');
    expect(inlineHtml).toContain('mc');
    expect(blockHtml).toContain('katex-display');

    // GHSA-238p-pmpm-9mq7 / trust:false check: javascript: links must not render as clickable href
    const untrustedAttempt = katex.renderToString('\\href{javascript:alert(1)}{click}', {
      throwOnError: false,
      trust: false,
      maxExpand: 1000,
      maxSize: 20,
    });
    expect(untrustedAttempt).not.toContain('href="javascript:');

    // Rich HTML note round-trip sanitization preserves math attributes while stripping dangerous payloads
    const dirtyNote =
      '<details open><summary>Derivations</summary>' +
      '<span data-type="inline-math" data-latex="E = mc^2"></span>' +
      '<svg onload="alert(1)"><script>evil()</script></svg>' +
      '<math xmlns="http://www.w3.org/1998/Math/MathML"><annotation-xml encoding="text/html"><img src=x onerror=alert(1)></annotation-xml><mrow><mi>x</mi></mrow></math>' +
      '</details>';
    const clean = sanitizeRichHtml(dirtyNote);
    expect(clean).toContain('data-latex="E = mc^2"');
    expect(clean).toContain('<details open="">');
    expect(clean).not.toContain('<script');
    expect(clean).not.toContain('<svg');
    expect(clean).not.toContain('annotation-xml');
    expect(clean).not.toContain('onerror');
  });

  it('configures PDF.js safely for authenticated HTTP Range streaming, zoom, search, navigation, and malformed PDF errors', async () => {
    const onProgress = vi.fn();
    const destroyMock = vi.fn().mockResolvedValue(undefined);
    const samplePages: Record<number, string> = {
      1: 'First page overview architecture',
      2: 'Second page storage invariants',
    };

    mockGetDocument.mockImplementation((opts: Record<string, unknown>) => {
      expect(opts.enableXfa).toBe(false);
      expect(opts.useWorkerFetch).toBe(false);
      expect(opts.withCredentials).toBe(true);
      expect(opts.disableAutoFetch).toBe(true);
      expect(opts.disableStream).toBe(true);
      expect(opts.rangeChunkSize).toBe(65536);
      expect(opts.maxImageSize).toBe(16 * 1024 * 1024);
      expect(opts.stopAtErrors).toBe(true);

      return {
        promise: Promise.resolve({
          numPages: 2,
          getPage: async (p: number) => ({
            getViewport: ({ scale }: { scale: number }) => ({ width: 612 * scale, height: 792 * scale }),
            render: () => ({ promise: Promise.resolve(), cancel: vi.fn() }),
            getTextContent: async () => ({ items: [{ str: samplePages[p] ?? '' }] }),
          }),
        }),
        destroy: destroyMock,
      };
    });

    const user = userEvent.setup();
    render(
      <Providers>
        <PdfViewerModal
          attachment={SAMPLE_ATTACHMENT}
          blob={null}
          contentUrl="/api/v1/attachments/00000000-0000-0000-0000-000000000099/content"
          downloadUrl="/api/v1/attachments/00000000-0000-0000-0000-000000000099/download"
          onReadingProgress={onProgress}
          open={true}
          onOpenChange={() => {}}
        />
      </Providers>,
    );

    await waitFor(() => {
      expect(screen.getByText('1 / 2')).toBeInTheDocument();
    });
    await waitFor(() => {
      expect(onProgress).toHaveBeenCalledWith(
        expect.objectContaining({ lastReadPage: 1, totalPages: 2, readingProgressPct: 50 }),
      );
    });

    // Zoom in and navigate to page 2
    await user.click(screen.getByRole('button', { name: 'Zoom in PDF' }));
    expect(screen.getByText('145%')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Next page' }));
    await waitFor(() => {
      expect(screen.getByText('2 / 2')).toBeInTheDocument();
    });

    // Search extracted text returns matching page pill
    await user.type(screen.getByLabelText('Search extracted PDF text'), 'overview');
    await user.click(screen.getByRole('button', { name: 'Find' }));
    await waitFor(() => {
      expect(screen.getByText('p.1')).toBeInTheDocument();
    });

    // Malformed PDF error surfaces safely without crashing
    mockGetDocument.mockImplementationOnce(() => ({
      promise: Promise.reject(new Error('Invalid PDF structure')),
      destroy: destroyMock,
    }));
    const badBlob = new Blob([buildSamplePdfBytes(['ok']).slice(0, 8)], { type: 'application/pdf' });
    render(
      <Providers>
        <PdfViewerModal
          attachment={{ ...SAMPLE_ATTACHMENT, id: '00000000-0000-0000-0000-000000000098' }}
          blob={badBlob}
          open={true}
          onOpenChange={() => {}}
        />
      </Providers>,
    );
    expect(await screen.findByRole('alert')).toHaveTextContent('Invalid PDF structure');
  });
});
