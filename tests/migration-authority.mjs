import { chromium } from '@playwright/test';
import { createServer } from 'vite';
import assert from 'node:assert/strict';
const mode = process.env.SIRIUSOS_WORKSPACE_MODE;
assert.ok(['server-review','server'].includes(mode) && process.env.SIRIUSOS_E2E_BACKEND === '1');
const vite = await createServer({server:{host:'127.0.0.1',port:4175,strictPort:true},logLevel:'error'});
let browser;
try {
  await vite.listen();
  browser = await chromium.launch();
  const page = await browser.newPage();
  await page.goto('http://127.0.0.1:4175/login');
  await page.getByLabel('Workspace Password').fill(process.env.SIRIUSOS_SYNTHETIC_OWNER);
  await page.getByRole('button',{name:/unlock workspace/i}).click();
  await page.getByRole('button',{name:'Lock Workspace',exact:true}).waitFor();
  await page.goto('http://127.0.0.1:4175/knowledge/notes');
  await page.getByRole('button',{name:'Synthetic reference',exact:true}).first().waitFor();
  const verified = await page.evaluate(async ({mode, stage})=>{
    const { workspaceService: api } = await import('/src/services/workspace.ts');
    const snapshot = await api.getSnapshot();
    const note = snapshot.notes.find(n => n.title === 'Synthetic reference');
    const item = snapshot.attachments.find(a=>a.id===note.attachmentIds[0]);
    const file = await api.getAttachmentBlob(item.id);
    const hash = await crypto.subtle.digest('SHA-256',await file.arrayBuffer());
    if (Array.from(new Uint8Array(hash),x=>x.toString(16).padStart(2,'0')).join('')!==item.contentHash) return false;
    if (mode === 'server-review') {
      const denied = await fetch('/api/v1/tasks',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
      if (denied.status!==403 || (await denied.json()).code!=='read_only') return false;
    } else if (stage) {
      if (!snapshot.tasks.some(t=>t.title==='Post-cutover work')) return false;
      const later = snapshot.notes.find(n=>n.title==='Later reading');
      if (!later?.attachmentIds.length) return false;
      const restored = await api.getAttachmentBlob(later.attachmentIds[0]);
      const {buildSamplePdfBytes} = await import('/src/test/samplePdf.ts');
      const bytes = new Uint8Array(await restored.arrayBuffer());
      const expected = new Uint8Array(buildSamplePdfBytes(['Later reading']));
      if (bytes.length !== expected.length || !expected.every((v,i)=>bytes[i]===v)) return false;
      if (stage==='restored') await api.createTask({title:'Replacement work'});
      else if (!snapshot.tasks.some(t=>t.title==='Replacement work')) return false;
    } else {
      const {buildSamplePdfBytes} = await import('/src/test/samplePdf.ts');
      const pdf = new File([buildSamplePdfBytes(['Later reading'])],'later.pdf',{type:'application/pdf'});
      const {attachment} = await api.uploadFile(pdf);
      await api.createNote({title:'Later reading',contentHtml:'<p>New</p>',attachmentIds:[attachment.id]});
      await api.createTask({title:'Post-cutover work'});
    }
    return (await indexedDB.databases()).length===0;
  },{mode,stage:process.env.SIRIUSOS_RECOVERY_STAGE});
  assert.ok(verified);
  await page.reload();
  await page.getByRole('button',{name:'Synthetic reference',exact:true}).first().waitFor();
  await page.getByRole('button',{name:'Migrated mathematics',exact:true}).first().click();
  const editor = page.getByLabel('Note document editor');
  await editor.locator('.katex').nth(2).waitFor();
  assert.equal(await editor.locator('.katex-error').count(),0);
  assert.ok((await editor.innerText()).includes('Unicode'));
  assert.equal(await editor.locator('pre').count(),1);
  const mathSource = () => editor.locator('.katex annotation').allTextContents();
  const formulas = await mathSource();
  assert.equal(formulas.length,3);
  assert.ok(formulas[0].includes("f'(x)"));
  if (mode==='server') {
    await editor.click();
    await page.keyboard.press('Control+End');
    const changed = page.waitForResponse(r=>r.request().method()==='PATCH' && r.url().includes('/notes/'));
    await page.keyboard.type(' after activation');
    assert.ok((await changed).ok());
    await page.reload();
    await editor.locator('.katex').nth(2).waitFor();
    assert.deepEqual(await mathSource(),formulas);
    assert.ok((await editor.innerText()).includes('after activation'));
    const history = await page.evaluate(async()=>{
      const {workspaceService:api}=await import('/src/services/workspace.ts');
      const snapshot=await api.getSnapshot();
      return snapshot.notes.find(n=>n.title==='Migrated mathematics').revisions.some(r=>r.title==='Early');
    });
    assert.ok(history);
    await page.goto('http://127.0.0.1:4175/execution/tasks');
    await page.getByText('Post-cutover work',{exact:true}).first().waitFor();
  }
  await page.getByRole('button',{name:'Lock Workspace',exact:true}).click();
  await page.waitForURL(/login/);
} finally {
  await browser?.close();
  await vite.close();
}
