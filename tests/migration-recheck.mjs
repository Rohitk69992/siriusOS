import assert from 'node:assert/strict';
import { join } from 'node:path';
import { chromium } from '@playwright/test';
import { createServer } from 'vite';

const folder = process.env.SIRIUSOS_MIGRATION_FIXTURE_DIR;
const origin = process.env.SIRIUSOS_FIXTURE_ORIGIN;
assert.match(origin,/^http:\/\/127\.0\.0\.1:\d+$/);
assert.equal(process.env.SIRIUSOS_USE_TEST_DB,'1');
const server = await createServer({server:{host:'127.0.0.1',port:Number(new URL(origin).port),strictPort:true},logLevel:'error'});
let browser;
try {
  await server.listen();
  browser = await chromium.launchPersistentContext(join(folder,'synthetic-profile'),{headless:true});
  const page = await browser.newPage();
  await page.route('**/__migration_fixture',route=>route.fulfill({contentType:'text/html',body:'<title>fixture</title>'}));
  await page.goto(origin+'/__migration_fixture');
  const download = page.waitForEvent('download');
  await page.evaluate(async()=>{
    const {createMigrationArchive} = await import('/src/storage/migrationArchive.ts');
    const repeated = await createMigrationArchive(location.origin);
    const link = document.createElement('a');
    link.href = URL.createObjectURL(repeated.blob);
    link.download = 'recheck.zip';
    link.click();
  });
  await (await download).saveAs(join(folder,'recheck.zip'));
} finally {
  await browser?.close();
  await server.close();
}
