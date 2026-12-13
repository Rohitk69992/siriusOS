import { openDB } from 'idb';
import { DB_NAME, DB_VERSION, type RawBlobRecord, type SiriusDBSchema } from './db';

// Never initialize the app service here. Its normal startup can migrate personal records.
export async function extractMigrationSource(expectedOrigin: string) {
  if (location.origin !== expectedOrigin) throw new Error('Migration source origin mismatch');
  const entries = await indexedDB.databases();
  if (!entries.some(entry => entry.name === DB_NAME && entry.version === DB_VERSION)) {
    throw new Error('Existing supported source database required');
  }
  const db = await openDB<SiriusDBSchema>(DB_NAME, undefined, {
    upgrade(_db, _old, _next, tx) { tx.abort(); },
  });
  try {
    if (db.version !== DB_VERSION || Array.from(db.objectStoreNames).join(',') !== 'blobs,workspace') {
      throw new Error('Unsupported source database layout');
    }
    const tx = db.transaction(['workspace', 'blobs'], 'readonly');
    const workspace = tx.objectStore('workspace');
    const readBlobs = async () => {
      const records: RawBlobRecord[] = [];
      let bytes = 0;
      let cursor = await tx.objectStore('blobs').openCursor();
      while (cursor) {
        const record = cursor.value;
        bytes += record.data.byteLength;
        if (bytes > 128 * 1024 ** 2 || records.length >= 4096) {
          throw new Error('Workspace exceeds bounded migration export size');
        }
        records.push(record);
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
