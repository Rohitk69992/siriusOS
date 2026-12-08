import type { Attachment } from '@/types/domain';

/** Server records stay separate from the IndexedDB prototype workspace during Phase 2.4. */
export interface ServerAttachment extends Omit<
  Attachment,
  'lastReadPage' | 'totalPages' | 'readingProgressPct' | 'extractedTextSnippet' | 'isDemo'
> {
  fileObjectId: string | null;
  version: number;
  lastReadPage: number | null;
  totalPages: number | null;
  readingProgressPct: number | null;
  extractedTextSnippet: string | null;
  integrityStatus?: string | null;
  verifiedPageCount?: number | null;
}

export interface StorageUsage {
  activeAttachments: number;
  archivedAttachments: number;
  trashedAttachments: number;
  physicalObjects: number;
  physicalBytes: number;
  publishedBytes: number;
  logicalAttachments: number;
  logicalBytes: number;
  orphanedBytes: number;
  reservedBytes: number;
  stagingBytes: number;
  quarantineBytes: number;
  quarantinedObjects: number;
  missingObjects: number;
  corruptedObjects: number;
  pendingObjects: number;
  pendingDeletionObjects: number;
  deduplicationSavingsBytes: number;
  quotaBytes: number;
  availableQuotaBytes: number;
  diskTotalBytes: number;
  diskFreeBytes: number;
}

export interface StorageVerifyInput {
  attachmentId?: string | null;
  fileObjectId?: string | null;
  limit?: number;
  offset?: number;
}

export interface StorageVerifyDetail {
  fileObjectId: string;
  storageKey: string;
  status: string;
}

export interface StorageVerifyResult {
  checked: number;
  verified: number;
  missing: number;
  corrupted: number;
  details: StorageVerifyDetail[];
}

export interface ReadingProgressUpdate {
  lastReadPage: number;
  totalPages?: number | null;
  readingProgressPct?: number | null;
  lastOpenedAt?: string | null;
  expectedVersion?: number | null;
}

export interface UploadAttachmentOptions {
  name?: string;
  collectionId?: string | null;
  tagIds?: string[];
  timeoutMs?: number;
}

const base = '/api/v1/attachments';

export function attachmentUrl(id: string, action: 'content' | 'download'): string {
  return `${base}/${encodeURIComponent(id)}/${action}`;
}

/** Reuse the Idempotency-Key with the same file after ambiguous network failures. */
export function uploadAttachment(
  file: File,
  csrf: string,
  key: string,
  signal: AbortSignal,
  progress?: (sent: number, total?: number) => void,
  options?: UploadAttachmentOptions,
): Promise<ServerAttachment> {
  return new Promise((resolve, reject) => {
    signal.throwIfAborted();
    const xhr = new XMLHttpRequest();
    const abort = () => xhr.abort();
    xhr.open('POST', `${base}/upload`);
    xhr.responseType = 'json';
    xhr.withCredentials = true;
    if (options?.timeoutMs && options.timeoutMs > 0) {
      xhr.timeout = options.timeoutMs;
    }
    xhr.setRequestHeader('X-CSRF-Token', csrf);
    xhr.setRequestHeader('Idempotency-Key', key);
    xhr.upload.onprogress = (e) => progress?.(e.loaded, e.lengthComputable ? e.total : undefined);
    xhr.onload = () => {
      if (xhr.status === 201 && xhr.response?.id) {
        resolve(xhr.response as ServerAttachment);
      } else {
        reject(
          Object.assign(new Error(xhr.response?.detail ?? 'Upload rejected'), {
            status: xhr.status,
            body: xhr.response,
          }),
        );
      }
    };
    xhr.onerror = () => reject(new Error('Upload outcome unknown'));
    xhr.ontimeout = () => reject(Object.assign(new Error('Upload timed out'), { status: 408 }));
    xhr.onabort = () => reject(new DOMException('Upload cancelled', 'AbortError'));
    xhr.onloadend = () => signal.removeEventListener('abort', abort);

    const form = new FormData();
    form.append('file', file);
    if (options?.name) {
      form.append('name', options.name);
    }
    if (options?.collectionId) {
      form.append('collectionId', options.collectionId);
    }
    if (options?.tagIds?.length) {
      form.append('tagIds', JSON.stringify(options.tagIds));
    }
    signal.addEventListener('abort', abort, { once: true });
    xhr.send(form);
  });
}

export async function getStorageUsage(signal?: AbortSignal): Promise<StorageUsage> {
  const res = await fetch(`${base}/storage`, {
    method: 'GET',
    credentials: 'include',
    signal,
  });
  if (!res.ok) {
    throw Object.assign(new Error('Failed to load storage usage'), { status: res.status });
  }
  return (await res.json()) as StorageUsage;
}

export async function verifyStorageIntegrity(
  csrf: string,
  payload: StorageVerifyInput = {},
  signal?: AbortSignal,
): Promise<StorageVerifyResult> {
  const res = await fetch(`${base}/storage/verify`, {
    method: 'POST',
    credentials: 'include',
    headers: {
      'Content-Type': 'application/json',
      'X-CSRF-Token': csrf,
    },
    body: JSON.stringify(payload),
    signal,
  });
  if (!res.ok) {
    throw Object.assign(new Error('Storage verification failed'), { status: res.status });
  }
  return (await res.json()) as StorageVerifyResult;
}

export async function updateReadingProgress(
  attachmentId: string,
  csrf: string,
  payload: ReadingProgressUpdate,
  currentVersion: number,
  signal?: AbortSignal,
): Promise<ServerAttachment> {
  const res = await fetch(`${base}/${encodeURIComponent(attachmentId)}/reading-progress`, {
    method: 'PATCH',
    credentials: 'include',
    headers: {
      'Content-Type': 'application/json',
      'X-CSRF-Token': csrf,
      'If-Match': `W/"${currentVersion}"`,
    },
    body: JSON.stringify(payload),
    signal,
  });
  if (!res.ok) {
    throw Object.assign(new Error('Reading progress update failed'), { status: res.status });
  }
  return (await res.json()) as ServerAttachment;
}
