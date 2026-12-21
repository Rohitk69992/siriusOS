import { getAuthStatus } from '../services/auth/authApi';
import { createMigrationArchive, freezeReviewedSource } from './migrationArchive';
import { DB_NAME } from './db';
import { assessSource, FROZEN_VERSION } from './migrationSource';

const output = document.querySelector('output')!;
const input = (name:string) => document.querySelector<HTMLInputElement>('#' + name)!.value.trim();
const buttons = document.querySelectorAll('button');
async function prepare(action:string) {
  const freeze = action === 'freeze';
  buttons.forEach(b=>b.disabled=true);
  try {
    const origin = input('origin');
    const snapshot = input('snapshot');
    if (!import.meta.env.DEV || window.top !== window.self || origin !== location.origin ||
        (action !== 'inventory' && !/^[a-f0-9]{64}$/.test(snapshot)) || !(await getAuthStatus()).authenticated) {
      throw new Error('Check authentication, exact source origin and reviewed fingerprint.');
    }
    if (action === 'inventory') {
      output.textContent = 'Measuring the source without changing it…';
      output.textContent = JSON.stringify(await assessSource(origin));
      return;
    }
    if (!freeze && !(await indexedDB.databases()).some(d=>d.name===DB_NAME && d.version===FROZEN_VERSION))
      throw new Error('Frozen source required.');
    output.textContent = 'Checking the source…';
    const result = freeze ? await freezeReviewedSource(origin,snapshot,input('approval'))
                          : await createMigrationArchive(origin);
    if (result.snapshotId !== snapshot) throw new Error('Source fingerprint changed.');
    const link = document.createElement('a');
    link.href = URL.createObjectURL(result.blob);
    link.download = freeze ? 'frozen-source.zip' : 'source-recheck.zip';
    link.click();
    setTimeout(()=>URL.revokeObjectURL(link.href),60000);
    output.textContent = 'Frozen fingerprint verified. Keep the downloaded archive private.';
  } catch {
    output.textContent = 'Stopped. Check sign-in, other tabs, approval and fingerprint. Verify the source state before retrying.';
  } finally {
    buttons.forEach(b=>b.disabled=false);
  }
}
buttons.forEach(b=>b.addEventListener('click',()=>void prepare(b.id)));
