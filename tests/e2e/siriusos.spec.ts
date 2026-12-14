import { expect, test, type Page } from '@playwright/test';
import path from 'node:path';
import fs from 'node:fs/promises';
import { buildSamplePdfBytes } from '../../src/test/samplePdf';

const ownerPassword = process.env.SIRIUSOS_SYNTHETIC_OWNER;
if (!ownerPassword || process.env.SIRIUSOS_E2E_BACKEND !== '1') {
  throw new Error('Run through backend/tests/test_storage_restart.py with RUN_WORKSPACE_E2E=1.');
}

async function unlockWorkspace(page: Page) {
  await page.goto('/login');
  await expect(page.getByText('Owner Access')).toBeVisible();
  await page.getByLabel('Workspace Password').fill(ownerPassword);
  await page.getByRole('button', { name: /unlock workspace/i }).click();
  await expect(page.getByRole('button', { name: 'Lock Workspace', exact: true })).toBeVisible();
}

function navLink(page: Page, name: string | RegExp) {
  return page.locator('aside[aria-label="Primary navigation"]').getByRole('link', {
    name,
    exact: typeof name === 'string',
  });
}

test.describe('SiriusOS Phase 1 E2E Verification (Clean Empty Workspace)', () => {
  test('1. Fresh empty workspace starts at zero counters and all empty modules render safely', async ({
    page,
  }) => {
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    page.on('console', (msg) => {
      if (msg.type() === 'error' && !msg.text().includes('401 (Unauthorized)')) errors.push(msg.text());
    });

    await page.goto('/knowledge/vault');
    await expect(page).toHaveURL(/\/login/);

    const navTiming = await page.evaluate(() => {
      const entry = performance.getEntriesByType('navigation')[0] as PerformanceNavigationTiming | undefined;
      return entry ? Math.round(entry.loadEventEnd - entry.startTime) : null;
    });
    console.log('Measured initial page loadEventEnd (ms):', navTiming);

    await page.getByLabel('Workspace Password').fill('wrong-pass');
    await page.getByRole('button', { name: /unlock workspace/i }).click();
    await expect(page.getByRole('alert')).toContainText(/invalid credentials|invalid password|incorrect password/i);

    await page.getByLabel('Workspace Password').fill(ownerPassword);
    await page.getByRole('button', { name: /unlock workspace/i }).click();
    await expect(page).toHaveURL(/\/knowledge\/vault/);
    await expect(page.getByText('Your resource library is empty.')).toBeVisible();

    // Navigate to Home and confirm all counters are zero and empty states render
    await navLink(page, 'Home').click();
    await expect(page.getByText('No tasks for today.')).toBeVisible();
    await expect(page.getByText('Your resource library is empty.')).toBeVisible();
    await expect(page.getByText('0 / 0 completed')).toBeVisible();

    // Verify all empty modules render cleanly with 0 crashes
    await navLink(page, 'Inbox').click();
    await expect(page.getByText('Your inbox is empty')).toBeVisible();

    await navLink(page, 'Notes').click();
    await expect(page.getByText("You haven't created any notes yet.")).toBeVisible();

    await navLink(page, 'Digital Library').click();
    await expect(page.getByText('No documents uploaded.')).toBeVisible();

    await navLink(page, 'Knowledge Graph').click();
    await expect(
      page.getByText('Create and connect your notes to begin building your knowledge graph.'),
    ).toBeVisible();

    await navLink(page, 'Projects').click();
    await expect(page.getByText("You haven't created any projects.")).toBeVisible();

    await navLink(page, 'Learning OS').click();
    await expect(page.getByText('No learning tracks created.')).toBeVisible();

    await navLink(page, 'Analytics').click();
    await expect(page.getByText('Not enough activity to display insights.')).toBeVisible();

    await navLink(page, 'Favorites').click();
    await expect(page.getByText('No items have been added to your favorites.')).toBeVisible();

    await navLink(page, 'Recent Activity').click();
    await expect(
      page.getByText('Your recent activity will appear here as you use SiriusOS.'),
    ).toBeVisible();

    // Reload and confirm no demo content regenerates
    await page.reload();
    await navLink(page, 'Home').click();
    await expect(page.getByText('0 / 0 completed')).toBeVisible();

    // Logout locks session
    await page.getByRole('button', { name: /lock workspace/i }).click();
    await expect(page).toHaveURL(/\/login/);

    expect(errors).toEqual([]);
  });

  test('2. Resource workflow: collection, tags, duplicate guard, edit, favorite, delete & restore', async ({
    page,
  }) => {
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await unlockWorkspace(page);

    await navLink(page, 'Knowledge Vault').click();
    await expect(page.getByText('Your resource library is empty.')).toBeVisible();

    await page.getByRole('button', { name: 'New collection' }).click();
    await page.getByLabel('Collection Name').fill('Distributed Systems');
    await page.getByRole('button', { name: 'Create' }).click();
    await expect(page.getByText('Distributed Systems')).toBeVisible();

    await page.getByRole('button', { name: 'Save resource' }).click();
    const resModal = page.getByRole('dialog');
    await resModal.getByLabel('Original URL').fill('javascript:alert(1)');
    await resModal.getByRole('button', { name: 'Save Resource' }).click();
    await expect(resModal.getByRole('alert')).toContainText(/unsafe url scheme/i);

    await resModal.getByLabel('Original URL').fill('https://raft.github.io/');
    await resModal.getByLabel('Title').fill('The Raft Consensus Algorithm');
    await resModal.getByLabel('Collection').selectOption({ label: 'Distributed Systems' });
    await resModal.getByLabel('New tag name').fill('consensus');
    await resModal.getByRole('button', { name: 'Add', exact: true }).click();
    await resModal.getByRole('button', { name: 'Save Resource' }).click();

    await expect(page.getByRole('link', { name: 'The Raft Consensus Algorithm' })).toBeVisible();

    // Reload to verify newly saved URL and collection persist
    await page.reload();
    await expect(page.getByRole('link', { name: 'The Raft Consensus Algorithm' })).toBeVisible();
    await expect(page.getByText('Distributed Systems').first()).toBeVisible();

    await page.getByRole('button', { name: 'Add Resource' }).click();
    const dupModal = page.getByRole('dialog');
    await dupModal.getByLabel('Original URL').fill('https://raft.github.io/?utm_source=test');
    await dupModal.getByRole('button', { name: 'Save Resource' }).click();
    await expect(dupModal.getByRole('alert')).toContainText(/duplicate url/i);
    await dupModal.getByRole('button', { name: 'Cancel' }).click();

    await page.getByLabel('Search Knowledge Vault').fill('Raft');
    await page.getByRole('link', { name: 'The Raft Consensus Algorithm' }).click();
    await expect(page).toHaveURL(/\/knowledge\/vault\//);

    await page.getByLabel('Title').fill('Raft Consensus Specification');
    await page.getByRole('button', { name: 'Save Changes' }).click();
    await page.getByRole('button', { name: 'Favorite' }).click();

    await page.getByRole('button', { name: 'Delete' }).click();
    await expect(page).toHaveURL(/\/knowledge\/vault$/);

    await navLink(page, /^Trash/).click();
    await expect(page.getByText('Raft Consensus Specification')).toBeVisible();
    await page.getByRole('button', { name: 'Restore' }).first().click();
    await navLink(page, 'Knowledge Vault').click();
    await expect(page.getByRole('link', { name: 'Raft Consensus Specification' })).toBeVisible();

    expect(errors).toEqual([]);
  });

  test('3. Document workflow: Tiptap formatting, code block, wiki-link backlink, and reload persistence', async ({
    page,
  }) => {
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await unlockWorkspace(page);

    await navLink(page, 'Notes').click();
    await expect(page.getByText("You haven't created any notes yet.")).toBeVisible();

    await page.getByRole('button', { name: 'Create note' }).click();
    await expect(page).toHaveURL(/knowledge\/notes\/[^/]+$/);
    const targetUrl = page.url();
    await page.getByLabel('Note title').fill('Target Concept Page');
    await page.waitForTimeout(600);

    await page.getByRole('button', { name: 'New Page' }).click();
    await expect(page).not.toHaveURL(targetUrl);
    await expect(page.getByLabel('Note title')).toHaveValue('Untitled Note');
    await page.getByLabel('Note title').fill('Source Analysis Note');
    await page.waitForTimeout(550);

    const editor = page.locator('[aria-label="Note document editor"]');
    await editor.click();
    await page.keyboard.type('Analyzing consensus safety properties.');
    await page.keyboard.press('Enter');
    await page.getByRole('button', { name: 'Code Block' }).click();
    await page.keyboard.type('const leaderEpoch = 42;');
    await page.keyboard.press('Enter');

    await page.getByRole('button', { name: 'Link Internal Page ([[' }).click();
    await page.getByPlaceholder('Search or create page...').fill('Target Concept Page');
    await page
      .locator('[aria-label="Insert internal page link"] button')
      .filter({ hasText: 'Target Concept Page' })
      .first()
      .click();

    await page.waitForTimeout(650);

    await page.getByRole('button', { name: 'Target Concept Page', exact: true }).first().click();
    await expect(page.getByText('Source Analysis Note').first()).toBeVisible();
    await expect(page.getByText(/Backlinks \(1\)/i)).toBeVisible();

    await page.reload();
    await expect(page.getByLabel('Note title')).toHaveValue('Target Concept Page');
    await expect(page.getByText(/Backlinks \(1\)/i)).toBeVisible();

    expect(errors).toEqual([]);
  });

  test('4. File workflow: upload real PDF, render via PDF.js, turn pages, reload & verify', async ({
    page,
  }, testInfo) => {
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await unlockWorkspace(page);

    await navLink(page, 'Digital Library').click();
    await expect(page.getByText('No documents uploaded.')).toBeVisible();

    const pdfPath = path.join(testInfo.outputDir, 'e2e-multi-page.pdf');
    await fs.mkdir(testInfo.outputDir, { recursive: true });
    await fs.writeFile(
      pdfPath,
      buildSamplePdfBytes([
        'E2E Test PDF — Page One\nSiriusOS Local IndexedDB PDF Persistence',
        'E2E Test PDF — Page Two\nVerified PDF.js Canvas Navigation',
      ]),
    );

    const fileInput = page.locator('input[type="file"]').first();
    await fileInput.setInputFiles(pdfPath);

    await expect(page.getByRole('heading', { name: 'e2e-multi-page.pdf' })).toBeVisible();

    const card = page
      .locator('div', { has: page.getByRole('heading', { name: 'e2e-multi-page.pdf' }) })
      .filter({ has: page.getByRole('button', { name: 'Read PDF' }) })
      .last();
    const openStarted = Date.now();
    await card.getByRole('button', { name: 'Read PDF' }).click();

    await expect(page.getByText('1 / 2')).toBeVisible({ timeout: 10_000 });
    await page.locator('canvas').waitFor({ state: 'visible' });

    console.log('WORKSPACE_CHECK timing pdf',Date.now()-openStarted);
    await page.getByRole('button', { name: 'Next page' }).click();
    await expect(page.getByText('2 / 2')).toBeVisible();

    const downloadStarted = Date.now();
    const downloadPromise = page.waitForEvent('download');
    await page.getByRole('button', { name: 'Download' }).click();
    const download = await downloadPromise;
    await download.path();
    console.log('WORKSPACE_CHECK timing download',Date.now()-downloadStarted);
    expect(download.suggestedFilename()).toBe('e2e-multi-page.pdf');

    await page.getByRole('button', { name: 'Close dialog' }).click();

    await page.reload();
    await expect(page.getByRole('heading', { name: 'e2e-multi-page.pdf' })).toBeVisible();

    expect(errors).toEqual([]);
  });

  test('5. Task & Project workflow: create user project, create task, move Kanban stage, complete & check metrics', async ({
    page,
  }) => {
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await unlockWorkspace(page);

    // Create a user project from scratch
    await navLink(page, 'Projects').click();
    await expect(page.getByText("You haven't created any projects.")).toBeVisible();
    await page.getByRole('button', { name: 'New project' }).first().click();
    const projModal = page.getByRole('dialog');
    await projModal.getByLabel('Project Name').fill('My Personal Research Project');
    await projModal.getByRole('button', { name: 'Create Project' }).click();
    await expect(page.getByRole('link', { name: 'My Personal Research Project' })).toBeVisible();

    // Create task and assign to the newly created user project
    await navLink(page, 'Tasks').click();
    await expect(page.getByText('No tasks created yet.')).toBeVisible();
    await page.getByRole('button', { name: 'Create task' }).click();
    const taskModal = page.getByRole('dialog');
    await taskModal.getByLabel('Task Title').fill('Benchmark IndexedDB query time');
    await taskModal.getByLabel('Priority', { exact: true }).selectOption('urgent');
    await taskModal.getByLabel('Project').selectOption({ label: 'My Personal Research Project' });
    await taskModal.getByRole('button', { name: 'Create Task' }).click();

    await expect(page.getByText('Benchmark IndexedDB query time')).toBeVisible();

    await page.getByRole('button', { name: 'Kanban Board' }).click();
    const stageSelect = page.getByLabel('Move "Benchmark IndexedDB query time" to column');
    await stageSelect.selectOption('in_progress');
    await stageSelect.selectOption('done');

    await navLink(page, 'Home').click();
    await expect(page.getByText('1 / 1 completed')).toBeVisible();

    expect(errors).toEqual([]);
  });

  test('6. Backup & Restore workflow: export user ZIP, clear workspace, restore ZIP & verify data + files', async ({
    page,
  }, testInfo) => {
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await unlockWorkspace(page);

    // Create a user resource
    await navLink(page, 'Knowledge Vault').click();
    await page.getByRole('button', { name: 'Save resource' }).click();
    const resModal = page.getByRole('dialog');
    await resModal.getByLabel('Original URL').fill('https://vitest.dev/guide/');
    await resModal.getByLabel('Title').fill('Vitest Guide Backup Marker');
    await resModal.getByRole('button', { name: 'Save Resource' }).click();
    await expect(page.getByRole('link', { name: 'Vitest Guide Backup Marker' })).toBeVisible();

    // Upload a user PDF
    await navLink(page, 'Digital Library').click();
    const pdfPath = path.join(testInfo.outputDir, 'user-backup-doc.pdf');
    await fs.mkdir(testInfo.outputDir, { recursive: true });
    await fs.writeFile(pdfPath, buildSamplePdfBytes(['User Backup PDF Page 1']));
    await page.locator('input[type="file"]').first().setInputFiles(pdfPath);
    await expect(page.getByRole('heading', { name: 'user-backup-doc.pdf' })).toBeVisible();

    // Export complete ZIP backup
    await navLink(page, 'Storage & Backup').click();
    await page.getByRole('tab', { name: /Backup & Restore/i }).click();

    const downloadPromise = page.waitForEvent('download');
    await page.getByRole('button', { name: /Download Full Backup/i }).click();
    const dl = await downloadPromise;
    const backupPath = path.join(testInfo.outputDir, 'exported-backup.zip');
    await dl.saveAs(backupPath);

    // Clear workspace completely
    await page.getByRole('tab', { name: /Storage Overview/i }).click();
    await page.getByRole('button', { name: 'Clear Entire Workspace' }).click();
    await page.getByRole('button', { name: 'Clear Everything' }).click();

    // Restore from ZIP backup
    await page.getByRole('tab', { name: /Backup & Restore/i }).click();
    const zipInput = page.locator('input[accept*=".zip"]');
    await zipInput.setInputFiles(backupPath);
    await expect(page.getByText(/Valid SiriusOS Backup Archive/i)).toBeVisible();
    await page.getByRole('button', { name: /Confirm & Restore Backup/i }).click();
    await page.getByRole('button', { name: 'Execute Restore' }).click();

    await navLink(page, 'Knowledge Vault').click();
    await expect(page.getByRole('link', { name: 'Vitest Guide Backup Marker' })).toBeVisible();
    await navLink(page, 'Digital Library').click();
    await expect(page.getByRole('heading', { name: 'user-backup-doc.pdf' })).toBeVisible();

    expect(errors).toEqual([]);
  });

  test('7. Responsive layouts (Desktop, Tablet, Mobile) and Light/Dark theme verification', async ({
    page,
  }) => {
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await unlockWorkspace(page);

    await page.setViewportSize({ width: 1440, height: 900 });
    await expect(page.locator('aside[aria-label="Primary navigation"]')).toBeVisible();
    const desktopOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth,
    );
    expect(desktopOverflow).toBe(false);

    await page.getByRole('button', { name: /Switch to Light theme/i }).click();
    await expect(page.locator('html')).toHaveClass(/light/);
    await page.getByRole('button', { name: /Switch to Midnight Dark theme/i }).click();
    await expect(page.locator('html')).toHaveClass(/dark/);

    await page.setViewportSize({ width: 768, height: 1024 });
    await navLink(page, 'Tasks').click();
    await expect(page.getByRole('heading', { name: 'Tasks', exact: true })).toBeVisible();
    const tabletOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth,
    );
    expect(tabletOverflow).toBe(false);

    await page.setViewportSize({ width: 390, height: 844 });
    await page.getByRole('button', { name: 'Open navigation menu' }).click();
    await expect(page.locator('aside[aria-label="Primary navigation"]').last()).toBeVisible();
    await navLink(page, 'Knowledge Vault').last().click();
    await expect(page.getByRole('heading', { name: 'Knowledge Vault' })).toBeVisible();

    const mobileOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth,
    );
    expect(mobileOverflow).toBe(false);

    expect(errors).toEqual([]);
  });

  test('8. Midnight Immersive: celestial canvas, motion & performance controls, and 2D/3D knowledge graph', async ({
    page,
  }) => {
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    page.on('console', (msg) => {
      if (msg.type() === 'error' && !msg.text().includes('401 (Unauthorized)')) errors.push(msg.text());
    });

    await page.goto('/login');
    await expect(page.getByText('Owner Access')).toBeVisible();
    await expect(page.locator('canvas').first()).toBeVisible();

    await page.getByLabel('Workspace Password').fill(ownerPassword);
    await page.getByRole('button', { name: /unlock workspace/i }).click();
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible();

    await navLink(page, 'Settings').click();
    await expect(page.getByRole('button', { name: 'Motion Off' })).toBeVisible();

    await page.getByRole('button', { name: 'Motion Off' }).click();
    await expect(page.locator('html')).toHaveAttribute('data-motion', 'off');

    await page.getByRole('switch', { name: /performance mode/i }).click();
    await expect(page.locator('html')).toHaveAttribute('data-performance', 'true');

    await page.getByRole('switch', { name: /performance mode/i }).click();
    await page.getByRole('button', { name: 'Full Motion' }).click();
    await expect(page.locator('html')).toHaveAttribute('data-motion', 'full');

    await navLink(page, 'Notes').click();
    await page.getByRole('button', { name: 'Create note' }).click();
    await page.getByLabel('Note title').fill('Graph Alpha Note');
    await page.waitForTimeout(450);

    await page.getByRole('button', { name: 'New Page' }).click();
    await page.getByLabel('Note title').fill('Graph Beta Note');
    await page.waitForTimeout(450);

    await page.getByRole('button', { name: 'Link Internal Page ([[' }).click();
    await page.getByPlaceholder('Search or create page...').fill('Graph Alpha Note');
    await page
      .locator('[aria-label="Insert internal page link"] button')
      .filter({ hasText: 'Graph Alpha Note' })
      .first()
      .click();
    await page.waitForTimeout(550);

    await navLink(page, 'Knowledge Graph').click();
    const svgGraph = page.locator('svg[aria-label="Interactive SiriusOS Knowledge Graph"]');
    await expect(svgGraph).toBeVisible();
    await svgGraph.locator('g.cursor-pointer').first().click();
    await page.getByRole('button', { name: /Focus Selected/i }).click();

    await page.getByRole('button', { name: '3D', exact: true }).click();
    await page.waitForTimeout(600);

    const region3d = page.getByRole('region', { name: 'Interactive 3D SiriusOS Knowledge Graph' });
    const has3d = (await region3d.count()) > 0;
    if (has3d) {
      await expect(region3d).toBeVisible();
      await expect(region3d.locator('canvas')).toBeVisible();
      await page.getByRole('button', { name: /Focus Selected/i }).click();
    } else {
      await expect(page.getByText(/WebGL is unavailable/i)).toBeVisible();
    }

    await page.getByRole('button', { name: '2D', exact: true }).click();
    await expect(svgGraph).toBeVisible();

    expect(errors).toEqual([]);
  });

  test('9. Adaptive Hybrid Dashboard: two-column layout, utility rail widgets, scratchpad persistence, and viewports', async ({
    page,
  }) => {
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    page.on('console', (msg) => {
      if (msg.type() === 'error' && !msg.text().includes('401 (Unauthorized)')) errors.push(msg.text());
    });

    await unlockWorkspace(page);
    await navLink(page, 'Home').click();
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.waitForTimeout(300);

    const rail = page.getByLabel('Home utility rail');
    const metricsNav = page.getByLabel('Workspace statistics');
    await expect(rail).toBeVisible();
    await expect(metricsNav).toBeVisible();

    const railBox = await rail.boundingBox();
    const metricsBox = await metricsNav.boundingBox();
    expect(railBox && metricsBox && railBox.x > metricsBox.x + 200).toBe(true);

    // Calendar interaction
    await page.getByRole('button', { name: 'Next month' }).click();
    await page.getByRole('button', { name: 'Previous month' }).click();

    // Scratchpad persistence across reload + save as Note without auto-clearing
    const pad = page.getByLabel('Quick scratchpad');
    await pad.fill('Hybrid workspace E2E note test');
    await pad.blur();
    await expect(page.getByText(/Saved locally/i)).toBeVisible();

    await page.getByRole('button', { name: /^Note$/i }).click();
    await expect(page.getByText(/Saved "Hybrid workspace E2E note test"/i)).toBeVisible();
    await expect(pad).toHaveValue('Hybrid workspace E2E note test');

    // Focus timer controls
    await page.getByRole('button', { name: 'Start focus timer' }).click();
    await expect(page.getByRole('button', { name: 'Pause focus timer' })).toBeVisible();
    await page.getByRole('button', { name: 'Pause focus timer' }).click();
    await expect(page.getByRole('button', { name: 'Resume focus timer' })).toBeVisible();

    // Collapse utility rail and confirm persistence across reload
    await page.getByRole('button', { name: 'Collapse utility rail' }).click();
    await expect(rail).toBeHidden();
    await page.reload();
    await expect(page.getByRole('button', { name: 'Show utility rail' })).toBeVisible();
    await page.getByRole('button', { name: 'Show utility rail' }).click();
    await expect(rail).toBeVisible();

    // Responsive check across desktop/laptop/tablet/mobile viewports
    for (const vp of [
      { width: 1920, height: 1080 },
      { width: 1366, height: 768 },
      { width: 1024, height: 768 },
      { width: 768, height: 1024 },
      { width: 390, height: 844 },
    ]) {
      await page.setViewportSize(vp);
      await page.waitForTimeout(150);
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth > document.documentElement.clientWidth,
      );
      expect(overflow, `Expected no overflow at ${vp.width}x${vp.height}`).toBe(false);
    }

    expect(errors).toEqual([]);
  });

  for (const failure of ['none', 'getItem', 'setItem', 'removeItem'] as const) {
  test('10. Offline logout recovery with storage failure ' + failure, async ({
    page,
  }) => {
    await unlockWorkspace(page);
    await expect(page).not.toHaveURL(/\/login/);

    const peer = await page.context().newPage();
    await peer.goto('/');
    await expect(peer.getByRole('heading', { level: 1 })).toBeVisible();
    const probe = '/api/v1/auth/verify';
    const original = await page.context().browser()!.newContext({
      storageState: { cookies: await page.context().cookies(), origins: [] },
      baseURL: new URL(page.url()).origin,
    });
    expect((await original.request.get(probe)).status()).toBe(200);
    if (failure !== 'none') {
      const block = (method: string) => {
        const original = Storage.prototype[method as 'getItem'];
        Object.defineProperty(Storage.prototype, method, { configurable: true, value: function (this: Storage, ...args: [string]) {
          if (args[0].startsWith('siriusos.logoutPending')) throw new DOMException('Blocked', 'QuotaExceededError');
          return original.apply(this, args);
        }});
      };
      await page.addInitScript(block, failure);
      await page.evaluate(block, failure);
    }
    const failed = page.waitForEvent('requestfailed', req => req.url().endsWith('/auth/logout'));
    // Interrupt backend logout connectivity cleanly
    await page.route('**/api/v1/auth/logout', (route) => route.abort('failed'));
    await page.getByRole('button', { name: 'Lock Workspace', exact: true }).click();

    await expect(page).toHaveURL(/\/login/);
    await expect(page.getByRole('button', { name: 'Confirm Server Lockout' })).toBeVisible();

    await failed;
    await expect(peer).toHaveURL(/\/login/);
    if (failure === 'none') expect(await page.evaluate(() => localStorage.getItem('siriusos.logoutPending'))).toBe('1');
    expect((await original.request.get(probe)).status()).toBe(200);
    // Refresh browser with backend still reachable on status endpoint: MUST NOT silently re-unlock!
    await page.reload();
    await expect(page).toHaveURL(/\/login/);
    await expect(page.getByText('Owner Access')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Confirm Server Lockout' })).toBeVisible();

    // Restore backend logout endpoint and confirm genuine server revocation
    await page.unroute('**/api/v1/auth/logout');
    await page.getByRole('button', { name: 'Confirm Server Lockout' }).click();
    await expect(page.getByRole('button', { name: 'Confirm Server Lockout' })).toBeHidden({ timeout: 10_000 });

    const authStatusRes = await page.request.get('/api/v1/auth/status');
    expect(authStatusRes.ok()).toBe(true);
    const authStatus = await authStatusRes.json();
    expect(authStatus.authenticated).toBe(false);
    expect((await original.request.get(probe)).status()).toBe(401);
    await original.close();
    await page.reload();
    await expect(page.getByText('Owner Access')).toBeVisible();
    if (failure === 'none') expect(await page.evaluate(() => localStorage.getItem('siriusos.logoutPending'))).toBeNull();
    await peer.close();
  });
  }
  test('Offline logout retry preserves a newer authenticated session', async ({page, browser, baseURL}) => {
    await unlockWorkspace(page);
    const original = await page.request.get('/api/v1/auth/status');
    const originalId = (await original.json()).current_session_id;
    expect(typeof originalId).toBe('string');
    const newer = await browser.newContext({ baseURL });
    try {
      const freshPage = await newer.newPage();
      await unlockWorkspace(freshPage);
      // Simulate an old pending marker surviving in a profile with a new cookie.
      await freshPage.evaluate(id => {
        localStorage.setItem('siriusos.logoutPending', '1');
        localStorage.setItem('siriusos.logoutPending.target', id);
      }, originalId);
      await freshPage.reload();
      await freshPage.getByRole('button', { name: 'Confirm Server Lockout' }).click();
      await expect(freshPage.getByRole('button', { name: 'Confirm Server Lockout' })).toBeHidden();
      expect((await page.request.get('/api/v1/auth/verify')).status()).toBe(401);
      expect((await freshPage.request.get('/api/v1/auth/verify')).status()).toBe(200);
      await freshPage.reload();
      await freshPage.getByRole('button', { name: 'Lock Workspace', exact: true }).click();
      await expect(freshPage).toHaveURL(/\/login/);
    } finally {
      await newer.close();
    }
  });
});
