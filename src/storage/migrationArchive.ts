import { blobToArrayBuffer } from '../utils/hash';
import { Zip, ZipPassThrough } from 'fflate';
import { DB_NAME, DB_VERSION } from './db';
import { FROZEN_VERSION, extractMigrationSource } from './migrationSource';
import { CURRENT_SCHEMA_VERSION } from './migrations';

async function digest(bytes: ArrayBuffer) {
  const hash = await crypto.subtle.digest('SHA-256', bytes);
  return Array.from(new Uint8Array(hash), b => b.toString(16).padStart(2, '0')).join('');
}

// IndexedDB preserves an explicitly undefined optional field. JSON would silently drop it.
function encodeDocument(value: unknown, paths: (string | number)[][], path: (string | number)[] = []): unknown {
  if (value === undefined) {
    paths.push(path);
    return null;
  }
  if (value === null || typeof value === 'string' || typeof value === 'boolean' ||
      (typeof value === 'number' && Number.isFinite(value))) return value;
  if (Array.isArray(value)) {
    return Array.from(value, (item, index) => {
      if (!Object.hasOwn(value, index)) throw new Error('Sparse source array requires an explicit mapping');
      return encodeDocument(item, paths, [...path, index]);
    });
  }
  if (typeof value !== 'object' || Object.getPrototypeOf(value) !== Object.prototype) {
    throw new Error('Unsupported source value in migration snapshot');
  }
  return Object.fromEntries(Object.entries(value).map(([key, item]) =>
    [key, encodeDocument(item, paths, [...path, key])]));
}

export async function createMigrationArchive(expectedOrigin: string) {
  const source = await extractMigrationSource(expectedOrigin);
  if (![0, 1, CURRENT_SCHEMA_VERSION].includes(source.snapshot.schemaVersion)) {
    throw new Error('Unsupported workspace schema for migration export');
  }
  // STORE entries are synchronous. Keep only Blob handles after each entry.
  // Never expose a download until the central directory has been emitted.
  const parts: Blob[] = [];
  let complete = false;
  let expanded = 0;
  const zip = new Zip((error, chunk, final) => {
    if (error) throw error;
    parts.push(new Blob([chunk as Uint8Array<ArrayBuffer>]));
    complete = final;
  });
  const append = (name: string, bytes: Uint8Array) => {
    expanded += bytes.byteLength;
    if (expanded > 672 * 1024 ** 2) throw new Error('Expanded archive exceeds limit');
    const entry = new ZipPassThrough(name);
    zip.add(entry);
    entry.push(bytes, true);
  };
  const checksums: Record<string, string> = {};
  const addJson = async (path: string, value: unknown) => {
    const bytes = new TextEncoder().encode(JSON.stringify(value));
    if (bytes.byteLength > 32 * 1024 ** 2) throw new Error('Structured payload exceeds export limit');
    checksums[path] = await digest(bytes.buffer);
    append(path, bytes);
  };
  const undefinedPaths: Record<string, (string | number)[][]> = {};
  for (const [name, value] of Object.entries({
    'workspace.json': source.snapshot, 'preferences.json': source.preferences, 'meta.json': source.meta,
  })) {
    undefinedPaths[name] = [];
    await addJson(name, encodeDocument(value, undefinedPaths[name]));
  }
  await addJson('undefined.json', undefinedPaths);
  const files = [];
  for (const record of source.blobs) {
    if (record.sizeBytes !== record.data.size) throw new Error('Stored binary size mismatch');
    const bytes = await blobToArrayBuffer(record.data);
    const sha256 = await digest(bytes);
    const archivePath = 'objects/' + sha256;
    if (!checksums[archivePath]) {
      append(archivePath, new Uint8Array(bytes));
      checksums[archivePath] = sha256;
    }
    files.push({ id: record.id, archivePath, updatedAt: record.updatedAt,
      sizeBytes: record.sizeBytes, mimeType: record.mimeType, sha256 });
  }
  await addJson('blobs.json', files);
  const identity = new TextEncoder().encode(JSON.stringify(Object.entries(checksums).sort()));
  const snapshotId = await digest(identity.buffer);
  await addJson('manifest.json', {
    format: 'siriusos-backup-zip', formatVersion: 2, purpose: 'migration',
    sourceOrigin: source.origin, databaseVersion: source.databaseVersion,
    workspaceSchemaVersion: source.snapshot.schemaVersion, snapshotId,
    exportedAt: new Date().toISOString(), checksums,
    recordCounts: Object.fromEntries(Object.entries(source.snapshot)
      .filter(([, value]) => Array.isArray(value)).map(([name, value]) => [name, value.length])),
  });
  zip.end();
  if (!complete) throw new Error('Incomplete migration archive');
  return { blob: new Blob(parts, { type: 'application/zip' }), snapshotId };
}


// Offline preparation only, from a dedicated page with no live app connection.
// The upgrade takes an exclusive lock. An outstanding tab cancels preparation
// even if that tab subsequently closes. No store or user record is rewritten.
export async function freezeReviewedSource(origin:string, reviewed:string, confirmation:string) {
  if (origin !== location.origin || !/^[a-f0-9]{64}$/.test(reviewed) ||
      confirmation !== 'FREEZE ' + reviewed) throw new Error('Source approval required.');
  if ((await createMigrationArchive(origin)).snapshotId !== reviewed) throw new Error('Source changed.');
  await new Promise<void>((resolve,reject)=>{
    const request = indexedDB.open(DB_NAME,FROZEN_VERSION);
    let cancelled = false;
    request.onblocked = () => {
      cancelled = true;
      reject(new Error('Close every other workspace tab and retry preparation.'));
    };
    request.onupgradeneeded = event=>{
      if (cancelled || event.oldVersion !== DB_VERSION) request.transaction?.abort();
    };
    request.onerror = ()=>reject(new Error('Could not freeze source.'));
    request.onsuccess = ()=>{
      request.result.close();
      if (!cancelled) resolve();
    };
  });
  const final = await createMigrationArchive(origin);
  if (final.snapshotId !== reviewed) throw new Error('Frozen source changed. Stop and review a new export.');
  return final;
}
