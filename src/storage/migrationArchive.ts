import JSZip from 'jszip';
import { extractMigrationSource } from './migrationSource';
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
  const zip = new JSZip();
  const checksums: Record<string, string> = {};
  const addJson = async (path: string, value: unknown) => {
    const bytes = new TextEncoder().encode(JSON.stringify(value));
    if (bytes.byteLength > 32 * 1024 ** 2) throw new Error('Structured payload exceeds export limit');
    checksums[path] = await digest(bytes.buffer);
    zip.file(path, bytes);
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
    if (record.sizeBytes !== record.data.byteLength) throw new Error('Stored binary size mismatch');
    const sha256 = await digest(record.data);
    const archivePath = 'objects/' + sha256;
    if (!checksums[archivePath]) {
      zip.file(archivePath, record.data, { createFolders: false });
      checksums[archivePath] = sha256;
    }
    files.push({ id: record.id, archivePath, updatedAt: record.updatedAt,
      sizeBytes: record.sizeBytes, mimeType: record.mimeType, sha256 });
  }
  await addJson('blobs.json', files);
  const identity = new TextEncoder().encode(JSON.stringify(Object.entries(checksums).sort()));
  const snapshotId = await digest(identity.buffer);
  zip.file('manifest.json', JSON.stringify({
    format: 'siriusos-backup-zip', formatVersion: 2, purpose: 'migration',
    sourceOrigin: source.origin, databaseVersion: source.databaseVersion,
    workspaceSchemaVersion: source.snapshot.schemaVersion, snapshotId,
    exportedAt: new Date().toISOString(), checksums,
    recordCounts: Object.fromEntries(Object.entries(source.snapshot)
      .filter(([, value]) => Array.isArray(value)).map(([name, value]) => [name, value.length])),
  }));
  return { blob: await zip.generateAsync({ type: 'blob', compression: 'STORE' }), snapshotId };
}
