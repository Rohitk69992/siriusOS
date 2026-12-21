import { blobToArrayBuffer } from '../../utils/hash';
import { describe, expect, it } from 'vitest';
import { extractMigrationSource } from '../migrationSource';
import { getSiriusDb, writeBlobRecord } from '../db';
import { createDefaultPreferences, createEmptySnapshot } from '../migrations';

describe('isolated migration source', () => {
  it('refuses a different origin and does not create a missing source', async () => {
    await expect(extractMigrationSource('https://different.invalid')).rejects.toThrow('origin');
    const before = await indexedDB.databases();
    if (!before.length) {
      await expect(extractMigrationSource(location.origin)).rejects.toThrow('Existing');
      expect(await indexedDB.databases()).toEqual(before);
    }
  });

  it('reads the persisted snapshot, preferences, metadata and exact binary bytes together', async () => {
    const db = await getSiriusDb();
    const snapshot = createEmptySnapshot();
    await db.put('workspace', snapshot, 'snapshot');
    await db.put('workspace', createDefaultPreferences(), 'preferences');
    await db.put('workspace', { initialized: true, createdAt: '2000-01-01' }, 'meta');
    await writeBlobRecord({ id: 'fixture', blob: new Blob(['abc']), sizeBytes: 3,
      mimeType: 'text/plain', updatedAt: '2000-01-01' });
    const source = await extractMigrationSource(location.origin);
    expect(source.snapshot).toEqual(snapshot);
    expect(Array.from(new Uint8Array(await blobToArrayBuffer(source.blobs[0].data)))).toEqual([97, 98, 99]);
    expect(await db.get('workspace', 'snapshot')).toEqual(snapshot);
  });
});
