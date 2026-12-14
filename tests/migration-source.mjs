import assert from 'node:assert/strict';
import { readFile, copyFile, mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { execFileSync } from 'node:child_process';
import { rehearseIndexedDbRestore } from './migration-recovery.mjs';
import { chromium } from '@playwright/test';
import { createServer } from 'vite';

const folder = await mkdtemp(join(tmpdir(), 'sirius-source-fixture-'));
const server = await createServer({ server: { host: '127.0.0.1', port: 0 }, logLevel: 'error' });
let browser, frozenContext;
try {
  await server.listen();
  const origin = server.resolvedUrls.local[0];
  browser = await chromium.launch({args:['--enable-precise-memory-info']});
  const context = process.env.SIRIUSOS_FREEZE_FIXTURE === '1'
    ? (frozenContext = await chromium.launchPersistentContext(join(process.env.SIRIUSOS_MIGRATION_FIXTURE_DIR,'synthetic-profile'), {headless:true}))
    : await browser.newContext();
  const page = await context.newPage();
  // No application initialization or network authentication is needed to inspect this fixture.
  await page.route('**/__migration_fixture', route => route.fulfill({ contentType: 'text/html', body: '<title>fixture</title>' }));
  await page.goto(new URL('/__migration_fixture', origin).href);
  const downloadPromise = page.waitForEvent('download');
  let fixture = {};
  if (process.env.SIRIUSOS_MIGRATION_FIXTURE_DIR) {
    fixture = JSON.parse(await readFile(join(process.env.SIRIUSOS_MIGRATION_FIXTURE_DIR, 'fixture.json'), 'utf8'));
  }
  const scaled = process.env.RUN_MIGRATION_256 === '1';
  const fileCount = scaled ? 8 : 2;
  const count = 1 + fileCount + Object.values(fixture['workspace.json'] || {}).reduce(
    (sum, items) => sum + (Array.isArray(items) ? items.length : 0), 0);
  const metrics = await page.evaluate(async ({sizeMiB, fixture, freeze, fileCount}) => {
    const { getSiriusDb, writeBlobRecord } = await import('/src/storage/db.ts');
    const { createEmptySnapshot, createDefaultPreferences } = await import('/src/storage/migrations.ts');
    const { createMigrationArchive } = await import('/src/storage/migrationArchive.ts');
    const { computeBlobSha256 } = await import('/src/utils/hash.ts');
    const db = await getSiriusDb();
    const snapshot = { ...createEmptySnapshot(), ...fixture['workspace.json'] };
    if (freeze) {
      const math = snapshot.notes[0];
      math.title = 'Migrated mathematics';
      math.contentHtml = String.raw`<p><strong>Unicode α <em>β</em></strong> <span data-type="inline-math" data-latex="f'(x)=\frac{d}{dx}x^2"></span></p><div data-type="block-math" data-latex="\begin{pmatrix}\alpha &amp; \beta \\ 0 &amp; 1\end{pmatrix}"></div><div data-type="block-math" data-latex="\sum_{i=1}^n i + \int_0^1 x\,dx"></div><pre><code>const value = 42;</code></pre><p>End</p>`;
    }
    const { buildSamplePdfBytes } = await import('/src/test/samplePdf.ts');
    let uniqueBytes = 0;
    const stamp = '2020-01-01T00:00:00.000Z';
    for (let n = 0; n < fileCount; n++) {
      const label = fileCount === 2 ? 'Synthetic' : 'Synthetic' + n;
      const blob = new Blob([buildSamplePdfBytes([label + 'x'.repeat(sizeMiB * 1024 ** 2), 'Second page'])], { type: 'application/pdf' });
      if (!n || fileCount > 2) uniqueBytes += blob.size;
      const id = crypto.randomUUID();
      snapshot.attachments.push({ id, name: 'fixture', originalName: 'fixture.pdf', mimeType: blob.type,
        sizeBytes: blob.size, contentHash: await computeBlobSha256(blob), createdAt: stamp,
        updatedAt: stamp, fileKind: 'pdf', collectionId: null, lastReadPage: 2, totalPages: 2, readingProgressPct: 100, lastOpenedAt: undefined, tagIds: [], favorite: false });
      await writeBlobRecord({ id, blob, mimeType: blob.type, updatedAt: stamp, sizeBytes: blob.size });
    }
    snapshot.notes.unshift({ id: crypto.randomUUID(), title: 'Synthetic reference', plainText: 'Read',
      contentHtml: '<p>Read</p>', parentId: null, sortOrder: 0, collectionId: null, tagIds: [],
      linkedNoteIds: [], linkedProjectIds: [], linkedResourceIds: [], linkedTopicIds: [],
      attachmentIds: [snapshot.attachments[0].id], revisions: [], favorite: true, pinned: false,
      createdAt: stamp, updatedAt: stamp });
    await db.put('workspace', snapshot, 'snapshot');
    await db.put('workspace', { ...createDefaultPreferences(), ...fixture['preferences.json'] }, 'preferences');
    await db.put('workspace', { initialized: true, createdAt: stamp }, 'meta');
    const { assessSource } = await import('/src/storage/migrationSource.ts');
    const info = await assessSource(location.origin);
    if (info.uniqueBytes !== uniqueBytes || info.logicalBytes !== (fileCount === 2 ? 2 : 1) * uniqueBytes ||
        info.databaseVersion !== 1 || info.fileCount !== fileCount) throw new Error('Inventory mismatch');
    const initialHeap = performance.memory.usedJSHeapSize;
    let highHeap = initialHeap;
    const sample = () => {highHeap = Math.max(highHeap,performance.memory.usedJSHeapSize)};
    const timer = setInterval(sample,10);
    const started = performance.now();
    let archive = await createMigrationArchive(location.origin);
    const exportMs = Math.round(performance.now() - started);
    clearInterval(timer);
    sample();
    const next = await createMigrationArchive(location.origin);
    if (archive.snapshotId !== next.snapshotId) throw new Error('Unstable snapshot fingerprint');
    const preferences = await db.get('workspace', 'preferences');
    await db.put('workspace', { ...preferences, quickScratchpad: 'synthetic change' }, 'preferences');
    const changed = await createMigrationArchive(location.origin);
    if (changed.snapshotId === archive.snapshotId) throw new Error('Source change went undetected');
    await db.put('workspace', preferences, 'preferences');
    if ((await createMigrationArchive(location.origin)).snapshotId !== archive.snapshotId) {
      throw new Error('Source no longer matches recovery snapshot');
    }
    if (freeze) {
      db.close();
      const {freezeReviewedSource} = await import('/src/storage/migrationArchive.ts');
      archive = await freezeReviewedSource(location.origin,archive.snapshotId,'FREEZE '+archive.snapshotId);
      await new Promise((resolve,reject)=>{
        const stale = indexedDB.open(db.name, 1);
        stale.onsuccess = ()=>reject(new Error('Stale writer accepted'));
        stale.onerror = ()=>stale.error.name === 'VersionError' ? resolve() : reject(stale.error);
      });
    }
    const anchor = document.createElement('a');
    anchor.href = URL.createObjectURL(archive.blob);
    anchor.download = 'synthetic.zip';
    anchor.click();
    return { exportMs, initialHeap, highHeap, archiveBytes: archive.blob.size, uniqueBytes };
  }, {freeze:process.env.SIRIUSOS_FREEZE_FIXTURE==='1',fileCount, sizeMiB: scaled ? 32 : process.env.RUN_MIGRATION_LARGE === '1' ? 48 : 0, fixture});
  console.log('migration-sample', metrics.exportMs, metrics.archiveBytes, metrics.uniqueBytes, metrics.initialHeap, metrics.highHeap);
  const archive = join(folder, 'synthetic.zip');
  await (await downloadPromise).saveAs(archive);
  const python = resolve('backend/.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
  const result = execFileSync(python, ['-m', 'app.cli.migration_archive', archive], { cwd: 'backend', encoding: 'utf8' });
  assert.deepEqual(JSON.parse(result), { records: count, logicalFiles: fileCount, physicalFiles: scaled ? fileCount : 1 });
  const inventory = execFileSync(python, ['-m', 'app.cli.migration_inventory', archive],
    { cwd: 'backend', encoding: 'utf8' });
  const analysis = JSON.parse(inventory);
  assert.equal(analysis.sourceRecords, count);
  assert.equal(analysis.existingIds, 0);
  assert.equal(analysis.nonUuidIds, 0);
  assert.equal(analysis.registryCollisions, 0);
  assert.equal(analysis.mappingBlocked, false);
  assert.equal(analysis.logicalBytes, (scaled ? 1 : 2) * analysis.uniqueBytes);
  await rehearseIndexedDbRestore(browser, origin, archive);
  if (process.env.SIRIUSOS_MIGRATION_FIXTURE_DIR) {
    await copyFile(archive, join(process.env.SIRIUSOS_MIGRATION_FIXTURE_DIR, 'synthetic.zip'), 1);
  }
  console.log('Verified recovery in an empty Chromium profile.');
  console.log('Verified Chromium source archive and stable fingerprint.',fileCount,metrics.uniqueBytes);
} finally {
  await frozenContext?.close();
  await browser?.close();
  await server.close();
  await rm(folder, { recursive: true, force: true });
}
