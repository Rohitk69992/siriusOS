import { openDB, type DBSchema, type IDBPDatabase } from 'idb';
import type { WorkspaceSnapshot } from '@/types/domain';
import type { WorkspacePreferences } from '@/types/settings';
import { blobToArrayBuffer } from '@/utils/hash';

export const DB_NAME = 'siriusos-db';
export const DB_VERSION = 1;

export interface StoredBlobRecord {
  id: string;
  blob: Blob;
  mimeType: string;
  sizeBytes: number;
  updatedAt: string;
}

export interface RawBlobRecord {
  id: string;
  data: ArrayBuffer;
  mimeType: string;
  sizeBytes: number;
  updatedAt: string;
}

export interface WorkspaceMetaRecord {
  initialized: boolean;
  demoCleanupVersion?: number;
  lastCleanupRemovedCount?: number;
  lastCleanupAt?: string;
  createdAt: string;
}

export interface SiriusDBSchema extends DBSchema {
  workspace: {
    key: 'snapshot' | 'preferences' | 'meta';
    value: WorkspaceSnapshot | WorkspacePreferences | WorkspaceMetaRecord;
  };
  blobs: {
    key: string;
    value: RawBlobRecord;
  };
}

export class StorageQuotaError extends Error {
  constructor(message = 'Browser storage quota exceeded while saving workspace data.') {
    super(message);
    this.name = 'StorageQuotaError';
  }
}

let dbPromise: Promise<IDBPDatabase<SiriusDBSchema>> | null = null;

export function resetDbConnectionForTests(): void {
  dbPromise = null;
}

export async function getSiriusDb(): Promise<IDBPDatabase<SiriusDBSchema>> {
  if (!dbPromise) {
    dbPromise = openDB<SiriusDBSchema>(DB_NAME, DB_VERSION, {
      upgrade(db) {
        if (!db.objectStoreNames.contains('workspace')) {
          db.createObjectStore('workspace');
        }
        if (!db.objectStoreNames.contains('blobs')) {
          db.createObjectStore('blobs', { keyPath: 'id' });
        }
      },
    });
  }
  return dbPromise;
}

function wrapStorageError(err: unknown): never {
  if (
    err instanceof DOMException &&
    (err.name === 'QuotaExceededError' || err.name === 'NS_ERROR_DOM_QUOTA_REACHED')
  ) {
    throw new StorageQuotaError();
  }
  throw err;
}

export async function readWorkspaceRecord<T>(
  key: 'snapshot' | 'preferences' | 'meta',
): Promise<T | undefined> {
  const db = await getSiriusDb();
  return (await db.get('workspace', key)) as T | undefined;
}

export async function writeWorkspaceRecord(
  key: 'snapshot' | 'preferences' | 'meta',
  value: WorkspaceSnapshot | WorkspacePreferences | WorkspaceMetaRecord,
): Promise<void> {
  try {
    const db = await getSiriusDb();
    await db.put('workspace', value, key);
  } catch (err) {
    wrapStorageError(err);
  }
}

export async function writeBlobRecord(record: StoredBlobRecord): Promise<void> {
  try {
    const data = await blobToArrayBuffer(record.blob);
    const db = await getSiriusDb();
    await db.put('blobs', {
      id: record.id,
      data,
      mimeType: record.mimeType,
      sizeBytes: record.sizeBytes,
      updatedAt: record.updatedAt,
    });
  } catch (err) {
    wrapStorageError(err);
  }
}

function hydrateBlobRecord(raw: RawBlobRecord): StoredBlobRecord {
  return {
    id: raw.id,
    blob: new Blob([raw.data], { type: raw.mimeType || 'application/octet-stream' }),
    mimeType: raw.mimeType,
    sizeBytes: raw.sizeBytes,
    updatedAt: raw.updatedAt,
  };
}

export async function readBlobRecord(id: string): Promise<StoredBlobRecord | undefined> {
  const db = await getSiriusDb();
  const raw = await db.get('blobs', id);
  return raw ? hydrateBlobRecord(raw) : undefined;
}

export async function deleteBlobRecord(id: string): Promise<void> {
  const db = await getSiriusDb();
  await db.delete('blobs', id);
}

export async function listAllBlobRecords(): Promise<StoredBlobRecord[]> {
  const db = await getSiriusDb();
  const all = await db.getAll('blobs');
  return all.map(hydrateBlobRecord);
}

export async function clearAllBlobs(): Promise<void> {
  const db = await getSiriusDb();
  await db.clear('blobs');
}

export async function estimateBrowserStorage(): Promise<{
  supported: boolean;
  usageBytes?: number;
  quotaBytes?: number;
}> {
  if (typeof navigator === 'undefined' || !navigator.storage?.estimate) {
    return { supported: false };
  }
  try {
    const est = await navigator.storage.estimate();
    return {
      supported: true,
      usageBytes: est.usage,
      quotaBytes: est.quota,
    };
  } catch {
    return { supported: false };
  }
}
