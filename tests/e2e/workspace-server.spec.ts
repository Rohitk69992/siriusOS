import { test, expect } from '@playwright/test';

test('Server workspace persists relational data and never falls back to IndexedDB', async ({ page }) => {
  test.setTimeout(300000);
  let start = Date.now();
  async function reads(label:string) {
    const metrics = await page.evaluate(() => {
      const requests = performance.getEntriesByType('resource') as PerformanceResourceTiming[];
      const api = requests.filter(r => r.name.includes('/api/v1/'));
      return [api.length,api.reduce((n,r)=>n+r.decodedBodySize,0),
        api.filter(r=>r.name.includes('/topics?')).length];
    });
    console.log('WORKSPACE_CHECK reads',label,...metrics);
  }
  function sample(label:string) {
    console.log('WORKSPACE_CHECK timing',label,Date.now()-start);
    start=Date.now();
  }
  if (process.env.SIRIUSOS_WORKSPACE_MODE !== 'server-test' || !process.env.SIRIUSOS_SYNTHETIC_OWNER)
    throw new Error('Isolated server fixture required');
  page.on('response', response => {
    if (response.status() >= 400 && response.url().includes('/api/v1/')) {
      console.log('WORKSPACE_CHECK rejection', response.status(), new URL(response.url()).pathname.split('/')[3]);
    }
  });
  await page.goto('/login');
  await page.getByLabel('Workspace Password').waitFor();
  sample('login');
  await page.getByLabel('Workspace Password').fill(process.env.SIRIUSOS_SYNTHETIC_OWNER);
  await page.getByRole('button',{name:/unlock workspace/i}).click();
  await expect(page.getByRole('button',{name:'Lock Workspace',exact:true})).toBeVisible();
  await expect(page.getByText('1 / 1 completed')).toBeVisible();
  sample('dashboard');
  await page.goto('/system/storage');
  await expect(page.getByText('Private File Vault', {exact:true})).toBeVisible();
  sample('storage');
  await page.goto('/knowledge/graph');
  await expect(page.getByRole('heading',{name:'Knowledge Graph'}).first()).toBeVisible();
  await expect(page.locator('svg[aria-label="Interactive SiriusOS Knowledge Graph"]')).toBeVisible();
  sample('graph');
  await page.keyboard.press('Control+k');
  await page.getByPlaceholder(/Search resources, notes/).fill('Target Concept');
  await expect(page.getByRole('dialog').getByText('Target Concept Page',{exact:true}).or(
    page.getByRole('dialog').locator('button').filter({hasText:'Target Concept Page'})).first()).toBeVisible();
  sample('search');
  await page.keyboard.press('Escape');
  await page.goto('/knowledge/notes');
  const target = page.getByRole('button',{name:'Target Concept Page',exact:true}).first();
  await target.waitFor();
  sample('notes');
  await target.click();
  await expect(page.getByLabel('Note title')).toHaveValue('Target Concept Page');
  await page.getByLabel('Note document editor').waitFor();
  sample('open');
  await page.getByRole('button',{name:'Insert Equation'}).click();
  const saved = page.waitForResponse(r=>r.request().method()==='PATCH' && r.url().includes('/notes/'));
  await page.getByRole('dialog').getByRole('button',{name:'Insert Equation'}).click();
  expect((await saved).ok()).toBe(true);
  sample('equation_save');
  await page.reload();
  await expect(page.locator('.katex').first()).toBeVisible();
  sample('equation_reload');
  await page.getByRole('button',{name:'Source Analysis Note',exact:true}).first().click();
  await expect(page.getByLabel('Note title')).toHaveValue('Source Analysis Note');
  // Lose the response after PostgreSQL commits. Keep the editor draft and
  // require manual comparison rather than replaying an ambiguous mutation.
  await page.route('**/api/v1/notes/*',async route=>{
    if (route.request().method() !== 'PATCH') return route.continue();
    const response = await route.fetch();
    expect(response.ok()).toBe(true);
    await route.abort();
  });
  const editor = page.getByLabel('Note document editor');
  await editor.getByText('Analyzing consensus safety properties.',{exact:false}).first().click();
  await expect(editor).toBeFocused();
  await editor.press('End');
  await editor.pressSequentially(' uncertain save');
  await expect(editor).toContainText('uncertain save');
  await expect(page.getByText(/Unsaved changes are held/)).toBeVisible();
  await page.unroute('**/api/v1/notes/*');
  // The lost response left our editor one version behind PostgreSQL.
  const stale = page.waitForResponse(r => r.request().method() === 'PATCH' && r.url().includes('/notes/'));
  await editor.pressSequentially(' stale');
  expect((await stale).status()).toBe(412);
  await page.getByRole('button', {name:'Compare server version'}).click();
  await expect(page.getByLabel('Server note source')).toHaveValue(/uncertain save/);
  await expect(page.getByLabel('Server note source')).not.toHaveValue(/ stale/);
  await page.getByRole('button', {name:'Discard my draft and use this version'}).click();
  await expect(editor).not.toContainText(' stale');
  const resumed = page.waitForResponse(r => r.request().method() === 'PATCH' && r.url().includes('/notes/'));
  await editor.click();
  await editor.press('End');
  await editor.pressSequentially(' resumed');
  expect((await resumed).ok()).toBe(true);
  await expect(page.getByText('Saving…',{exact:true})).toHaveCount(0);
  await page.evaluate(async()=>{
    const {request} = await import('/src/services/workspaceApi.ts');
    await request('auth/logout',{method:'POST'});
  });
  await editor.getByText('Analyzing consensus safety properties.',{exact:false}).first().click();
  await expect(editor).toBeFocused();
  await editor.press('End');
  await editor.pressSequentially(' offline draft');
  await expect(editor).toContainText('offline draft');
  await expect(page.getByLabel('Workspace Password')).toBeVisible({timeout:10000});
  await page.getByLabel('Workspace Password').fill(process.env.SIRIUSOS_SYNTHETIC_OWNER);
  await page.getByRole('button',{name:/unlock workspace/i}).click();
  const recovered = page.getByLabel('Recovered note source');
  await expect(recovered).toHaveValue(/offline draft/);
  await page.getByRole('button',{name:'Discard recovered drafts'}).click();
  await expect(recovered).toHaveCount(0);
  const counts = await page.evaluate(async () => {
    const { workspaceService: api } = await import('/src/services/workspace.ts');
    const snapshot = await api.getSnapshot();
    const changed = snapshot.notes.find(n=>n.title==='Source Analysis Note');
    if (!changed.contentHtml.includes('resumed') || !changed.contentHtml.includes('uncertain save') || changed.contentHtml.includes('offline draft'))
      throw new Error('Ambiguous save was not reconciled correctly');
    return [snapshot.notes.length, snapshot.attachments.length, snapshot.tasks.length,
      snapshot.projects.length, (await indexedDB.databases()).length];
  });
  console.log('WORKSPACE_CHECK counts', ...counts);
  expect(counts).toEqual([2,1,1,1,0]);
  const otherTab = await page.context().newPage();
  await otherTab.goto('/');
  await otherTab.getByRole('button',{name:'Lock Workspace',exact:true}).waitFor();
  await page.exposeFunction('editGoalElsewhere', async (id:string,version:number) => {
    await otherTab.evaluate(async ({id,version}) => {
      const {request} = await import('/src/services/workspaceApi.ts');
      await request('goals/'+id,{method:'PATCH',version,body:{title:'Concurrent'}});
    },{id,version});
  });
  const persisted = await page.evaluate(async () => {
    const { workspaceService: api } = await import('/src/services/workspace.ts');
    const inbox = await api.createInboxItem({title:'Review',content:'Read'});
    const {convertInbox} = await import('/src/services/serverWorkspace.ts');
    await convertInbox({id:inbox.id,targetType:'task'});
    const project = await api.createProject({name:'Integration',milestones:[{title:'First milestone'}]});
    const dependency = await api.createTask({title:'Prerequisite',projectId:project.id});
    await api.createTask({title:'Dependent',dependencyIds:[dependency.id],projectId:project.id});
    await api.createGoal({title:'Practice'});
    await api.createCalendarEvent({title:'Study',date:'2026-12-13'});
    await api.recordFocusSession({title:'Read',focusDurationMinutes:5,startedAt:'2026-12-13T09:00:00Z',
      endedAt:'2026-12-13T09:05:00Z',elapsedSeconds:300});
    const track = await api.createLearningTrack({name:'Research',modules:[{title:'Introduction',topics:[{title:'Consensus',practiceQuestions:[{prompt:'Why quorum?',answer:'Overlap'}]}]}]});
    const topic = track.modules[0].topics[0];
    await api.updateLearningTrack(track.id,{modules:[{...track.modules[0],topics:[{
      ...topic,revisionHistory:[{confidence:4,notes:'Reviewed'}],
    }]}]});
    await api.createLearningSession({trackId:track.id,topicId:track.modules[0].topics[0].id,
      startTime:'2026-12-13T09:00:00Z',endTime:'2026-12-13T09:05:00Z',durationMinutes:5});
    const seed = await api.getSnapshot();
    const values = {text:'Project',long_text:'Line one\nLine two',number:12.75,date:'2026-12-13',
      checkbox:false,select:'A',multi_select:['A','B'],status:'B',url:'https://example.org/',
      relation:seed.notes[0].id,file:seed.attachments[0].id};
    const properties = Object.keys(values).map(type=>({id:type,name:type,type,
      ...(['select','multi_select','status'].includes(type) ? {options:['A','B']} : {}),
      ...(type==='relation' ? {relationTarget:'notes'} : {})}));
    for (const id of ['blank','explicit','omitted']) properties.push({id,name:id,type:'text'});
    Object.assign(values,{blank:'',explicit:null});
    const db = await api.createDatabase({name:'Projects',properties});
    const created = await api.updateDatabase(db.id,{records:[{id:crypto.randomUUID(),values}]});
    values.number = 0;
    await api.updateDatabase(db.id,{records:[{...created.records[0],values}]});
    await api.updateDatabase(db.id,{name:'Planning'});
    await api.getSnapshot();
    const {request} = await import('/src/services/workspaceApi.ts');
    const summary = await request('learning/tracks?summary=true');
    if (summary.items[0].totalTopics !== 1 || summary.items[0].modules[0].topics.length !== 0)
      throw new Error('Invalid learning outline');
    const state = await api.getSnapshot();
    const savedTopic = state.learningTracks[0].modules[0].topics[0];
    if (savedTopic.practiceQuestions[0].answer !== 'Overlap' || savedTopic.revisionHistory[0].confidence !== 4 ||
        !state.projects.some(p=>p.milestones.some(m=>m.title==='First milestone')) ||
        !state.tasks.some(t=>t.dependencyIds.includes(dependency.id)))
      throw new Error('Relationship readback failed');
    const remote = state.goals[0];
    await window.editGoalElsewhere(remote.id,remote.version);
    let conflict = false;
    try { await api.updateGoal(remote.id,{title:'Stale'}); } catch(e) { conflict = e.status===412; }
    const cells = state.databases[0].records[0].values;
    return [conflict,!Object.hasOwn(cells,'omitted') && Object.keys(values).every(k=>JSON.stringify(values[k])===JSON.stringify(cells[k])),
      state.tasks.some(t=>t.title==='Review'),state.goals[0].title,state.calendarEvents[0].title,state.focusSessions[0].title,
      state.learningTracks[0].modules[0].topics[0].title,state.learningSessions[0].durationMinutes,state.databases[0].name];
  });
  expect(persisted).toEqual([true,true,true,'Practice','Study','Read','Consensus',5,'Planning']);
  start=Date.now();
  await otherTab.close();
  await page.getByRole('button',{name:'Compare current record'}).click();
  await expect(page.getByText(/Concurrent · version/)).toBeVisible();
  await page.getByRole('button',{name:'Discard local edits and reload this view'}).click();
  await page.getByLabel('Note title').waitFor();
  expect(await page.evaluate(async () => {
    const {workspaceService:api}=await import('/src/services/workspace.ts');
    const {request}=await import('/src/services/workspaceApi.ts');
    const goal = (await request('goals')).items[0];
    await api.updateGoal(goal.id,{title:'Reviewed'});
    return (await request('goals/'+goal.id)).title;
  })).toBe('Reviewed');
  start=Date.now();
  await page.goto('/knowledge/databases');
  await expect(page.getByRole('button',{name:/Planning/}).first()).toBeVisible();
  sample('database');
  await page.evaluate(async ()=>{
    const {workspaceService:api}=await import('/src/services/workspace.ts');
    const modules=Array.from({length:13},(_,i)=>({title:'Part '+i,topics:Array.from({length:i===12?101:200},
      (_,j)=>({title:'Synthetic lesson '+(i*200+j)}))}));
    await api.createLearningTrack({name:'Large syllabus',modules});
  });
  start=Date.now();
  await page.goto('/learning');
  await expect(page.getByText(/Large syllabus.*2501 topics complete/)).toBeVisible({timeout:20000});
  sample('outline');
  await expect(page.getByRole('heading',{name:'Learning OS'}).first()).toBeVisible({timeout:60000});
  sample('learning_render');
  await page.getByRole('button', {name:/Large syllabus.*2501 topics complete/}).click();
  await page.getByRole('button',{name:'View topics in Part 0', exact:true}).click();
  await expect(page.getByText('1–25 of 200')).toBeVisible();
  sample('visible_page');
  await reads('learning');
  await expect(page.getByText('Synthetic lesson 25',{exact:true})).toHaveCount(0);
  await page.getByRole('button',{name:'Next topics'}).click();
  await expect(page.getByText('26–50 of 200')).toBeVisible();
  await page.getByLabel('Search track topics').fill('Synthetic lesson 2500');
  await expect(page.getByText('1–1 of 1')).toBeVisible();
  const competency = page.getByLabel('Competency level for Synthetic lesson 2500');
  const topicWrite = page.waitForResponse(r => r.request().method()==='PATCH' && r.url().includes('/learning/topics/'));
  await competency.selectOption('4');
  expect((await topicWrite).ok()).toBe(true);
  await page.reload();
  await page.getByRole('button', {name:/Large syllabus.*2501 topics complete/}).click();
  await page.getByLabel('Search track topics').fill('Synthetic lesson 2500');
  await expect(page.getByText('1–1 of 1')).toBeVisible();
  await expect(competency).toHaveValue('4', {timeout:10000});
  await page.route('**/api/v1/workspace/snapshot**', route => route.abort());
  await page.goto('/knowledge/graph');
  await expect(page.getByText(/Workspace unavailable/)).toBeVisible();
  expect(await page.evaluate(async () => (await indexedDB.databases()).length)).toBe(0);
  await page.unroute('**/api/v1/workspace/snapshot**');
  await page.getByRole('button',{name:'Retry'}).first().click();
  await expect(page.getByRole('heading',{name:'Knowledge Graph'}).first()).toBeVisible({timeout:60000});
  // No request reaches PostgreSQL on either send. A subsequent user retry
  // must carry the same identity, including after the automatic retry failed.
  const keys = new Set<string>();
  let sends = 0;
  await page.route('**/api/v1/resources', async route => {
    if (route.request().method() !== 'POST') return route.continue();
    keys.add(route.request().headers()['idempotency-key']);
    if (++sends <= 2) return route.abort();
    const response = await route.fetch();
    await new Promise(resolve => setTimeout(resolve,300));
    return route.fulfill({response});
  });
  const retryCount = await page.evaluate(async () => {
    const {workspaceService:api}=await import('/src/services/workspace.ts');
    const {request}=await import('/src/services/workspaceApi.ts');
    const resource={title:'Network fixture',url:'https://example.org/interrupted'};
    let rejected=false;
    try { await api.createResource(resource); } catch (error) { rejected=error.status===0; }
    if (!rejected || (await request('resources?search=Network%20fixture')).total) return -1;
    await api.createResource(resource);
    return (await request('resources?search=Network%20fixture')).total;
  });
  expect([keys.size,sends,retryCount]).toEqual([1,3,1]);
  await page.unroute('**/api/v1/resources');
  let unkeyed = 0;
  await page.route('**/api/v1/tasks', async route => {
    if (route.request().method() !== 'POST') return route.continue();
    unkeyed++;
    await route.fetch();
    await route.abort();
  });
  expect(await page.evaluate(async () => {
    const {workspaceService:api}=await import('/src/services/workspace.ts');
    const {request}=await import('/src/services/workspaceApi.ts');
    for (let n=0; n<2; n++) {
      try { await api.createTask({title:'Ambiguous task'}); } catch { /* read back below */ }
    }
    return (await request('tasks?search=Ambiguous%20task')).total;
  })).toBe(1);
  expect(unkeyed).toBe(1);
  await page.getByRole('button',{name:'I checked the server result'}).click();
  await page.unroute('**/api/v1/tasks');
  // Drop the first committed import response and verify replay through PostgreSQL.
  const identities = new Set<string>();
  let attempts = 0;
  await page.route('**/api/v1/imports/batch',async route => {
    identities.add(route.request().headers()['idempotency-key']);
    const result = await route.fetch();
    expect(result.ok()).toBe(true);
    if (++attempts === 1) return route.abort();
    expect(result.headers()['x-idempotent-replay']).toBe('true');
    return route.fulfill({response:result});
  });
  const batch = await page.evaluate(async () => {
    const {workspaceService:api}=await import('/src/services/workspace.ts');
    const {request}=await import('/src/services/workspaceApi.ts');
    const items=[{title:'Batch fixture',contentHtml:'<p>Preserved</p>'}];
    await api.bulkImportNotes(items);
    await api.bulkImportNotes(items);
    return (await request('notes?search=Batch%20fixture')).total;
  });
  expect([attempts,identities.size,batch]).toEqual([3,1,1]);
  await page.unroute('**/api/v1/imports/batch');
  if (process.env.RUN_WORKSPACE_SCALE === '1') {
    const cdp = await page.context().newCDPSession(page);
    const heap = async () => {
      await cdp.send('HeapProfiler.collectGarbage');
      return (await cdp.send('Runtime.getHeapUsage')).usedSize;
    };
    await page.evaluate(async () => {
      const {workspaceService:api} = await import('/src/services/workspace.ts');
      for (let start = 0; start < 1000; start += 100) {
        const numbers = Array.from({length:100},(_,i) => i+start);
        await api.bulkImportNotes(numbers.map(n => ({
          title:'Scale note ' + n,contentHtml:'<p>' + 'Synthetic reading '.repeat(40) + '</p>',
        })));
        await api.bulkImportResources(numbers.map(n => ({
          title:'Scale resource ' + n,url:'https://example.org/scale/' + n,
        })));
      }
    });
    for (const scope of ['full','overview']) {
      const measured = await page.evaluate(async scope => {
        const {serverSnapshot} = await import('/src/services/serverWorkspace.ts');
        performance.setResourceTimingBufferSize(5000);
        performance.clearResourceTimings();
        const start = performance.now();
        const data = await serverSnapshot(undefined, scope==='full' ? undefined : '/');
        const ms = Math.round(performance.now()-start);
        const reads = performance.getEntriesByType('resource').filter(e => e.name.includes('/api/v1/'));
        const topics = data.learningTracks.flatMap(t => t.modules.flatMap(m => m.topics)).length;
        return [reads.length, reads.reduce((sum,r) => sum + r.decodedBodySize,0), ms,
          data.overviewNoteCount ?? data.notes.length, data.overviewResourceCount ?? data.resources.length,
          data.notes.length, data.databases.length, topics];
      },scope);
      console.log('WORKSPACE_CHECK scale',scope,...measured,await heap());
      expect(measured[3]).toBe(1003);
      expect(measured[4]).toBeGreaterThanOrEqual(1000);
      if (scope === 'overview') {
        expect(measured[5]).toBeLessThan(40);
        expect(measured.slice(6)).toEqual([0,0]);
      }
    }
    start=Date.now();
    await page.goto('/');
    await page.getByText(/completed$/).first().waitFor();
    sample('scale_dashboard');
    await reads('dashboard');
    const baseline = await heap();
    const sidebar = page.locator('aside[aria-label="Primary navigation"]');
    for (let i=0; i<3; i++) {
      start=Date.now();
      await sidebar.getByRole('link',{name:'Notes',exact:true}).click();
      await page.getByRole('button',{name:'Next',exact:true}).first().click();
      await page.getByLabel('Filter notes').fill('Scale note 999');
      await page.getByRole('button',{name:'Scale note 999',exact:true}).first().click();
      await expect(page.getByLabel('Note title')).toHaveValue('Scale note 999');
      sample('scale_note');
      await sidebar.getByRole('link',{name:'Knowledge Vault',exact:true}).click();
      await page.getByRole('button',{name:'Next resources'}).click();
      await expect(page.getByText(/matching resources.*page 2/)).toBeVisible();
      sample('scale_vault');
      console.log('WORKSPACE_CHECK scale retained',i,await heap());
    }
    console.log('WORKSPACE_CHECK scale browser heap',baseline,await heap());
  }
  await page.getByRole('button',{name:'Lock Workspace',exact:true}).click();
  await expect(page).toHaveURL(/login/);
});
