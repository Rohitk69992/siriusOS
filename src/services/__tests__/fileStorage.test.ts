import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  attachmentUrl,
  getStorageUsage,
  updateReadingProgress,
  uploadAttachment,
  verifyStorageIntegrity,
} from '../fileStorage';

describe('fileStorage Phase 2.4 typed HTTP client', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('builds safe URLs and fetches genuine storage usage & verify contracts', async () => {
    expect(attachmentUrl('id with/slash', 'content')).toBe('/api/v1/attachments/id%20with%2Fslash/content');
    expect(attachmentUrl('1234', 'download')).toBe('/api/v1/attachments/1234/download');

    const mockUsage = {
      activeAttachments: 2,
      archivedAttachments: 0,
      trashedAttachments: 1,
      physicalObjects: 2,
      physicalBytes: 2048,
      publishedBytes: 2048,
      logicalAttachments: 3,
      logicalBytes: 4096,
      orphanedBytes: 0,
      reservedBytes: 0,
      stagingBytes: 0,
      quarantineBytes: 0,
      quarantinedObjects: 0,
      missingObjects: 0,
      corruptedObjects: 0,
      pendingObjects: 0,
      pendingDeletionObjects: 0,
      deduplicationSavingsBytes: 2048,
      quotaBytes: 1000000,
      availableQuotaBytes: 997952,
      diskTotalBytes: 100000000,
      diskFreeBytes: 50000000,
    };

    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({ ok: true, json: async () => mockUsage })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ checked: 2, verified: 2, missing: 0, corrupted: 0, details: [] }),
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ id: 'att-1', version: 2, lastReadPage: 4 }),
      });

    vi.stubGlobal('fetch', fetchMock);

    const usage = await getStorageUsage();
    expect(usage.deduplicationSavingsBytes).toBe(2048);
    expect(fetchMock).toHaveBeenNthCalledWith(
      1,
      '/api/v1/attachments/storage',
      expect.objectContaining({ method: 'GET', credentials: 'include' }),
    );

    const verifyRes = await verifyStorageIntegrity('csrf-123', { limit: 10 });
    expect(verifyRes.verified).toBe(2);
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      '/api/v1/attachments/storage/verify',
      expect.objectContaining({
        method: 'POST',
        credentials: 'include',
        headers: expect.objectContaining({ 'X-CSRF-Token': 'csrf-123' }),
      }),
    );

    const updated = await updateReadingProgress('att-1', 'csrf-123', { lastReadPage: 4 }, 1);
    expect(updated.version).toBe(2);
    expect(fetchMock).toHaveBeenNthCalledWith(
      3,
      '/api/v1/attachments/att-1/reading-progress',
      expect.objectContaining({
        method: 'PATCH',
        headers: expect.objectContaining({
          'If-Match': 'W/"1"',
          'X-CSRF-Token': 'csrf-123',
        }),
      }),
    );
  });

  it('supports multipart upload progress, metadata fields, cancellation, and error mapping', async () => {
    const controller = new AbortController();
    const progressCalls: Array<[number, number | undefined]> = [];

    class FakeXhr {
      responseType = '';
      withCredentials = false;
      timeout = 0;
      status = 201;
      response: unknown = { id: 'att-99', version: 1, name: 'Custom Title' };
      headers: Record<string, string> = {};
      upload: { onprogress?: (e: ProgressEvent) => void } = {};
      onload?: () => void;
      onerror?: () => void;
      onabort?: () => void;
      ontimeout?: () => void;
      onloadend?: () => void;
      open() {}
      setRequestHeader(k: string, v: string) {
        this.headers[k] = v;
      }
      send(body: FormData) {
        expect(body.get('name')).toBe('Custom Title');
        this.upload.onprogress?.({ loaded: 5, total: 10, lengthComputable: true } as ProgressEvent);
        this.onload?.();
        this.onloadend?.();
      }
      abort() {
        this.onabort?.();
        this.onloadend?.();
      }
    }

    vi.stubGlobal('XMLHttpRequest', FakeXhr);
    const file = new File(['hello'], 'doc.txt', { type: 'text/plain' });
    const res = await uploadAttachment(
      file,
      'csrf-tok',
      'idem-1',
      controller.signal,
      (s, t) => progressCalls.push([s, t]),
      { name: 'Custom Title', collectionId: 'col-1', tagIds: ['tag-1'] },
    );

    expect(res.id).toBe('att-99');
    expect(progressCalls).toEqual([[5, 10]]);

    const aborted = new AbortController();
    aborted.abort();
    await expect(uploadAttachment(file, 'csrf-tok', 'idem-2', aborted.signal)).rejects.toThrow();
  });
});
