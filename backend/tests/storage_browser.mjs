// Run only via test_storage_restart.py. No workspace frontend or persistent profile.
import { chromium } from 'playwright';
import { buildSamplePdfBytes } from '../../src/test/samplePdf.ts';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

const input = JSON.parse(readFileSync(0, 'utf8'));
const browser = await chromium.launch();
try {
  const page = await browser.newPage();
  await page.route('**/fixture', route => route.fulfill({contentType:'text/html',body:'<canvas></canvas>'}));
  for (const file of ['pdf.mjs','pdf.worker.mjs']) {
    await page.route('**/'+file, route => route.fulfill({
      contentType:'text/javascript',path:resolve('../node_modules/pdfjs-dist/build',file),
    }));
  }
  let ranges = 0;
  page.on('response', r => { if (r.status() === 206 && r.url().endsWith('/content')) ranges++; });
  await page.goto(input.origin+'/fixture');
  const pdf = buildSamplePdfBytes(['First page', 'Second page', ...Array(1100).fill('Range fixture')]);
  const result = await page.evaluate(async ({input,bytes}) => {
    const check = (ok, what) => { if (!ok) throw Error(what); };
    const api = async (url, options) => {
      const r = await fetch('/api/v1/'+url,options);
      check(r.ok, url.split('/')[0]+' '+r.status);
      return r;
    };
    const pre = (await (await api('auth/csrf')).json()).csrf_token;
    const login = await api('auth/unlock',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':pre},
      body:JSON.stringify({password:input.password})});
    const headers = {'X-CSRF-Token':(await login.json()).csrf_token};
    const original = new Uint8Array(bytes);
    const digest = async b => Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',b)),x=>x.toString(16).padStart(2,'0')).join('');
    const sha = await digest(original);
    let id = input.id;
    if (!id) {
      const form = new FormData();
      form.append('file',new Blob([original],{type:'application/pdf'}),'synthetic.pdf');
      const created = await api('attachments/upload',{method:'POST',headers,body:form});
      check(created.status===201,'upload');
      id = (await created.json()).id;
    }
    const url = 'attachments/'+id;
    const meta = await api(url);
    const data = await meta.json();
    check(data.contentHash===sha && data.sizeBytes===original.length,'metadata');
    if (input.id) check(data.lastReadPage===2 && data.favorite && data.fileObjectId===input.object,'progress or binding');
    const lib = await import('/pdf.mjs');
    lib.GlobalWorkerOptions.workerSrc='/pdf.worker.mjs';
    const start = performance.now();
    const task = lib.getDocument({url:'/api/v1/'+url+'/content',withCredentials:true,enableXfa:false,
      useWorkerFetch:false,disableStream:true,disableAutoFetch:true,rangeChunkSize:65536,maxImageSize:16000000});
    const doc = await task.promise;
    const canvas = document.querySelector('canvas');
    let first;
    for (const [num,scale] of [[1,1],[2,1],[2,1.5]]) {
      const page = await doc.getPage(num);
      const viewport = page.getViewport({scale});
      canvas.width = viewport.width;
      canvas.height = viewport.height;
      await page.render({canvas,viewport}).promise;
      check(canvas.getContext('2d').getImageData(0,0,canvas.width,canvas.height).data.some(x=>x<128),'blank page');
      if (num===1) first = Math.round(performance.now()-start);
    }
    const totalPages = doc.numPages;
    await task.destroy();
    if (!input.id) {
      const rp = await api(url + '/reading-progress', {
        method: 'PATCH',
        headers: { ...headers, 'If-Match': meta.headers.get('ETag'), 'Content-Type': 'application/json' },
        body: JSON.stringify({ lastReadPage: 2, totalPages }),
      });
      await api(url, {
        method: 'PATCH',
        headers: { ...headers, 'If-Match': rp.headers.get('ETag'), 'Content-Type': 'application/json' },
        body: JSON.stringify({ favorite: true }),
      });
    }
    const usage = await (await api('attachments/storage')).json();
    check(usage.physicalObjects >= 1 && usage.activeAttachments >= 1 && usage.quotaBytes > 0, 'storage usage');
    const download = await (await api(url + '/download')).arrayBuffer();
    check(download.byteLength === original.length && (await digest(download)) === sha, 'download');
    await api('auth/logout',{method:'POST',headers});
    check((await fetch('/api/v1/'+url+'/content',{headers:{Range:'bytes=0-9'}})).status===401,'logout');
    return {id,object:data.fileObjectId,first,bytes:original.length};
  }, {input,bytes:Array.from(pdf)});
  console.log(JSON.stringify({...result,ranges}));
} finally {
  await browser.close();
}
