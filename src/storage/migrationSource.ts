import { blobToArrayBuffer } from '../utils/hash';
import { SUPPORTED_ATTACHMENT_EXTENSIONS, validateAttachmentDescriptor } from '../utils/filePolicy';
import { openDB } from 'idb';
import { DB_NAME, DB_VERSION, type RawBlobRecord, type SiriusDBSchema } from './db';

// Version 2 has identical records and stores. Only the migration reader may open
// it. Existing v1 clients must release their connections before this can commit.
export const FROZEN_VERSION = 2;

// Never initialize the app service here. Its normal startup can migrate personal records.
export async function extractMigrationSource(expectedOrigin: string) {
  if (location.origin !== expectedOrigin) throw new Error('Migration source origin mismatch');
  const entries = await indexedDB.databases();
  if (!entries.some(entry => entry.name === DB_NAME && (entry.version === DB_VERSION || entry.version === FROZEN_VERSION))) {
    throw new Error('Existing supported source database required');
  }
  const db = await openDB<SiriusDBSchema>(DB_NAME, undefined, {
    upgrade(_db, _old, _next, tx) { tx.abort(); },
  });
  try {
    if (![DB_VERSION, FROZEN_VERSION].includes(db.version) || Array.from(db.objectStoreNames).join(',') !== 'blobs,workspace') {
      throw new Error('Unsupported source database layout');
    }
    const tx = db.transaction(['workspace', 'blobs'], 'readonly');
    const workspace = tx.objectStore('workspace');
    const readBlobs = async () => {
      // Capture immutable browser-managed handles while the cursor transaction is
      // live. Awaiting Web Crypto here would allow IndexedDB to auto-commit.
      const records: (Omit<RawBlobRecord, 'data'> & { data: Blob })[] = [];
      let bytes = 0;
      let cursor = await tx.objectStore('blobs').openCursor();
      while (cursor) {
        const record = cursor.value;
        bytes += record.data.byteLength;
        if (Object.prototype.toString.call(record.data) !== '[object ArrayBuffer]' || record.data.byteLength > 128 * 1024 ** 2 || bytes > 512 * 1024 ** 2 || records.length >= 4096) {
          throw new Error('Workspace exceeds bounded migration export size');
        }
        records.push({ ...record, data: new Blob([record.data]) });
        cursor = await cursor.continue();
      }
      return records;
    };
    const [keys, snapshot, preferences, meta, blobs] = await Promise.all([
      workspace.getAllKeys(), workspace.get('snapshot'), workspace.get('preferences'),
      workspace.get('meta'), readBlobs(), tx.done,
    ]);
    if (!snapshot || !preferences || !meta || !('schemaVersion' in snapshot) || !('ownerName' in preferences) || !('initialized' in meta) || keys.length !== 3) {
      throw new Error('Incomplete or unknown workspace records');
    }
    return { origin: expectedOrigin, databaseVersion: db.version, snapshot, preferences, meta, blobs };
  } finally {
    db.close();
  }
}

/** Read-only inventory. Never opens a writer or constructs an archive. */
export async function assessSource(origin: string) {
  const source = await extractMigrationSource(origin);
  const seen = new Set<string>();
  let logicalBytes = 0, uniqueBytes = 0, largestFile = 0;
  for (const {data, sizeBytes} of source.blobs) {
    if (sizeBytes !== data.size) throw new Error('Invalid source size');
    const hash = await crypto.subtle.digest('SHA-256', await blobToArrayBuffer(data));
    const key = Array.from(new Uint8Array(hash)).join(',');
    logicalBytes += sizeBytes;
    largestFile = Math.max(largestFile, sizeBytes);
    if (!seen.has(key)) uniqueBytes += sizeBytes;
    seen.add(key);
  }
  const blobById = new Map(source.blobs.map((b) => [b.id, b]));
  const unsupportedAttachments = source.snapshot.attachments
    .map((att) => {
      const resolvedMime = att.mimeType || blobById.get(att.id)?.mimeType || 'application/octet-stream';
      const check = validateAttachmentDescriptor({
        originalName: att.originalName,
        mimeType: resolvedMime,
        fileKind: att.fileKind,
        sizeBytes: att.sizeBytes,
        allowGenericFallback: false,
      });
      return check.valid
        ? null
        : { id: att.id, fileKind: att.fileKind, mimeType: resolvedMime, reason: check.reason };
    })
    .filter((entry): entry is NonNullable<typeof entry> => entry !== null);
  return {
    origin, databaseVersion: source.databaseVersion, schemaVersion: source.snapshot.schemaVersion,
    records: Object.fromEntries(Object.entries(source.snapshot)
      .filter(([,value]) => Array.isArray(value)).map(([name,value]) => [name,value.length])),
    logicalBytes, uniqueBytes, largestFile, binaryLimit: 512 * 1024 ** 2,
    fileCount: source.blobs.length, uniqueFiles: seen.size,
    supportedAttachmentExtensions: [...SUPPORTED_ATTACHMENT_EXTENSIONS],
    unsupportedAttachmentCount: unsupportedAttachments.length,
    unsupportedAttachments,
  };
}
