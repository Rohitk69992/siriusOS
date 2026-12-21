import assert from 'node:assert/strict';

// The caller supplies a private immutable copy already checked by the offline archive validator.
export async function rehearseIndexedDbRestore(browser, origin, validatedArchive) {
  const recovery = await browser.newContext();
  try {
    const page = await recovery.newPage();
    await page.route('**/__restore_fixture', route => route.fulfill({
      contentType: 'text/html', body: '<input type="file">',
    }));
    await page.goto(new URL('/__restore_fixture', origin).href);
    await page.locator('input').setInputFiles(validatedArchive);
    const verified = await page.evaluate(async () => {
      const { default: JSZip } = await import('/node_modules/jszip/dist/jszip.min.js?url').then(async ({default: url}) => {
        await new Promise((resolve, reject) => {
          const script = document.createElement('script');
          script.src = url;
          script.onload = resolve;
          script.onerror = reject;
          document.head.appendChild(script);
        });
        return { default: window.JSZip };
      });
      const zip = await JSZip.loadAsync(await document.querySelector('input').files[0].arrayBuffer());
      const json = async name => JSON.parse(await zip.file(name).async('string'));
      const manifest = await json('manifest.json');
      const { DB_NAME, getSiriusDb } = await import('/src/storage/db.ts');
      if ((await indexedDB.databases()).some(db => db.name === DB_NAME)) throw new Error('Recovery target occupied');
      const workspace = await json('workspace.json');
      const preferences = await json('preferences.json');
      const meta = await json('meta.json');
      const docs = { 'workspace.json': workspace, 'preferences.json': preferences, 'meta.json': meta };
      for (const [name, paths] of Object.entries(await json('undefined.json'))) {
        for (const path of paths) {
          let parent = docs[name];
          for (const key of path.slice(0, -1)) {
            if (!Object.hasOwn(parent, key)) throw new Error('Invalid recovery field');
            parent = parent[key];
          }
          const key = path.at(-1);
          if (!Object.hasOwn(parent, key) || parent[key] !== null) throw new Error('Invalid recovery value');
          Object.defineProperty(parent, key, { value: undefined, enumerable: true, writable: true, configurable: true });
        }
      }
      const blobs = [];
      for (const { id, mimeType, sizeBytes, updatedAt, archivePath } of await json('blobs.json')) {
        blobs.push({ id, mimeType, sizeBytes, updatedAt, data: await zip.file(archivePath).async('arraybuffer') });
      }
      const db = await getSiriusDb();
      const tx = db.transaction(['workspace', 'blobs'], 'readwrite');
      const store = tx.objectStore('workspace');
      await Promise.all([store.add(workspace, 'snapshot'), store.add(preferences, 'preferences'),
        store.add(meta, 'meta'), ...blobs.map(blob => tx.objectStore('blobs').add(blob)), tx.done]);
      const { createMigrationArchive } = await import('/src/storage/migrationArchive.ts');
      const rebuilt = await createMigrationArchive(location.origin);
      return rebuilt.snapshotId === manifest.snapshotId;
    });
    assert.equal(verified, true, 'Recovered source fingerprint differs');
  } finally {
    await recovery.close();
  }
}
