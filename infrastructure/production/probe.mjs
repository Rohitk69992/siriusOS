// Disposable loopback staging only. Supply the generated synthetic password on stdin.
import { chromium } from 'playwright'
import { readFileSync } from 'node:fs'
import { randomBytes, randomUUID, createHash } from 'node:crypto'
import { zipSync } from 'fflate'
import assert from 'node:assert/strict'

const mode = process.argv[2]
const password = readFileSync(0, 'utf8').trim()
assert(/^[a-f0-9]{64}$/.test(password) && ['review','write','check','limits','ui'].includes(mode))
const origin = 'https://localhost:18443'
const browser = await chromium.launch({args:['--enable-unsafe-swiftshader']})
try {
  const ctx = await browser.newContext({baseURL:origin, ignoreHTTPSErrors:true})
  const api = ctx.request
  const url = p => '/api/v1/' + p
  const get = async p => {
    const r = await api.get(url(p))
    assert.equal(r.status(),200,p+' HTTP '+r.status())
    return r.json()
  }
  let headers = {Origin:origin,'X-CSRF-Token':(await get('auth/csrf')).csrf_token}
  const post = (p,data,h={}) => api.post(url(p),{data,headers:{...headers,...h}})
  if(mode==='limits'){
    let limited = false
    for(let i=1;i<=7;i++){
      headers['X-CSRF-Token']=(await get('auth/csrf')).csrf_token
      const r=await post('auth/unlock',{password:randomUUID()},{'X-Forwarded-For':'192.0.2.'+i})
      if(r.status()===429){limited=true;break}
      assert.equal(r.status(),401)
    }
    assert(limited)
  } else {
    for(const p of ['/docs','/redoc','/openapi.json','/vault','/points','/api/v1/imports/migration/preview','/api/v1/unknown']){
      const r=await api.get(p)
      assert.equal(r.status(),404,p)
      assert(!r.headers()['content-type']?.includes('text/html'))
    }
    assert.equal((await post('auth/setup',{})).status(),404)
    assert.equal((await api.get(url('notes'))).status(),401)
    assert.equal((await api.get(url('notes'),{headers:{'X-Sirius-Workspace':'legacy'}})).status(),403)
    const login=await post('auth/unlock',{password},{'X-Forwarded-Proto':'http'})
    assert.equal(login.status(),200)
    assert(login.headers()['strict-transport-security'])
    headers['X-CSRF-Token']=(await login.json()).csrf_token
    assert((await ctx.cookies()).some(c=>c.secure && c.httpOnly && c.sameSite==='Strict' && c.name.startsWith('__Host-')))
    const notes=(await get('notes')).items
    assert(notes.length>=2)
    const pdf=(await get('attachments')).items.find(a=>a.name.includes('Consistency'))
    const range=await api.get(url('attachments/'+pdf.id+'/content'),{headers:{Range:'bytes=0-3'}})
    assert.equal(range.status(),206)
    assert.equal((await range.body()).toString(),'%PDF')
    if(mode==='review'){
      assert.equal((await post('notes',{title:'Rejected'})).status(),403)
      // Leave a live readback session for the offline activation check.
    } else {
      if(mode==='write'){
        assert.equal((await post('notes',{}, {'X-CSRF-Token':'invalid'})).status(),403)
        assert.equal((await post('notes',{}, {Origin:'https://invalid.example'})).status(),403)
        const samples=[]
        for(let i=0;i<25;i++){
          const start=performance.now()
          await get('dashboard/summary')
          samples.push(performance.now()-start)
        }
        samples.sort((a,b)=>a-b)
        console.log('HTTPS dashboard n=25 p50/p95 ms',samples[12].toFixed(1),samples[23].toFixed(1))
        for(const p of ['tasks','projects','calendar/events','databases','resources','revisions/queue','preferences','graph','search?q=MVCC']){
          const data=await get(p)
          assert(Object.keys(data).length,p)
          if(p==='search?q=MVCC') assert(JSON.stringify(data).includes('PostgreSQL'))
        }
        const parent=notes.find(n=>n.title.startsWith('Backup Consistency'))
        assert((await get('graph/backlinks/note/'+parent.id)).items.length)
        const topic=(await get('learning/tracks')).items[0].modules[0].topics[0]
        const rev=await post('revisions/'+topic.id+'/attempts',{confidence:4},{'If-Match':String(topic.version)})
        assert.equal(rev.status(),201)
        const h={'Idempotency-Key':randomUUID()}
        if(!notes.some(n=>n.title==='Production rehearsal')){
          assert.equal((await post('notes',{title:'Production rehearsal',contentHtml:'<p>Original draft</p>'})).status(),201)
        }
        const zip=Buffer.from(zipSync({'sample.txt':randomBytes(1048576)},{level:0}))
        const start=performance.now()
        const upload=()=>api.post(url('attachments/upload'),{headers:{...headers,...h},multipart:{file:{name:'sample.zip',mimeType:'application/zip',buffer:zip}}})
        const up=await upload()
        assert.equal(up.status(),201)
        console.log('ZIP bytes and upload ms',zip.length,(performance.now()-start).toFixed(1))
        const file=await up.json()
        assert(file.id===(await (await upload()).json()).id)
        assert(file.contentHash===createHash('sha256').update(zip).digest('hex'))
        assert(zip.equals(await (await api.get(url('attachments/'+file.id+'/download'))).body()))
      }
      if(mode==='check'){
        assert((await get('backup/status')).primaryDestinationAvailable)
        assert(notes.some(n=>n.title==='Production rehearsal'))
        const zip=(await get('attachments')).items.find(a=>a.name.includes('sample'))
        const download=await api.get(url('attachments/'+zip.id+'/download'))
        assert.equal(download.status(),200)
        assert(zip.contentHash===createHash('sha256').update(await download.body()).digest('hex'))
      }
      if(mode==='ui'){
        const page=await ctx.newPage()
        page.setDefaultTimeout(15000)
        await page.addInitScript(()=>{
          window.violations=[]
          addEventListener('securitypolicyviolation',e=>window.violations.push(e.effectiveDirective))
        })
        const check=async()=>assert.deepEqual(await page.evaluate(()=>window.violations),[])
        await page.goto('/')
        await page.getByRole('button',{name:'Lock Workspace',exact:true}).waitFor()
        await page.waitForTimeout(1300)
        await page.locator('canvas').first().waitFor()
        assert(await page.evaluate(()=>document.fonts.check('16px Inter')))
        await check()
        await page.goto('/knowledge/library?item='+pdf.id)
        await page.getByLabel('Next page').click()
        await page.locator('canvas').first().waitFor()
        await page.getByLabel('Previous page').click()
        await check()
        await page.goto('/knowledge/notes/'+notes.find(n=>n.title.startsWith('Backup Consistency')).id)
        await page.locator('.katex').first().waitFor()
        await check()
        await page.goto('/knowledge/notes/'+notes.find(n=>n.title==='Production rehearsal').id)
        const editor=page.getByLabel('Note document editor')
        await editor.click()
        await editor.press('End')
        let lost
        const committed=new Promise(resolve=>{lost=resolve})
        await page.route('**/api/v1/notes/*',async route=>{
          if(route.request().method()!=='PATCH') return route.continue()
          const response=await route.fetch()
          lost(response.status())
          await route.abort()
        })
        await editor.pressSequentially(' uncertain save')
        await page.getByText(/Unsaved changes are held/).waitFor()
        assert.equal(await committed,200)
        await page.unroute('**/api/v1/notes/*')
        const stale=page.waitForResponse(r=>r.request().method()==='PATCH'&&r.url().includes('/notes/'))
        await editor.pressSequentially(' stale')
        assert.equal((await stale).status(),412)
        await page.getByRole('button',{name:'Compare server version'}).click()
        assert((await page.getByLabel('Server note source').inputValue()).includes('uncertain save'))
        await page.getByRole('button',{name:'Discard my draft and use this version'}).click()
        await check()
        await page.emulateMedia({reducedMotion:'reduce'})
        await page.setViewportSize({width:390,height:844})
        await page.goto('/knowledge/vault')
        await page.getByText('PostgreSQL MVCC Internals').first().waitFor()
        assert(await page.evaluate(async()=>matchMedia('(prefers-reduced-motion: reduce)').matches &&
          document.documentElement.scrollWidth<=innerWidth && !(await indexedDB.databases()).length))
        await check()
      }
      headers['X-CSRF-Token']=(await get('auth/csrf')).csrf_token
      const cookies=await ctx.cookies()
      assert((await post('auth/logout',{})).ok())
      await ctx.addCookies(cookies)
      assert.equal((await api.get(url('notes'))).status(),401)
    }
  }
  console.log(mode,'passed')
} finally { await browser.close() }
