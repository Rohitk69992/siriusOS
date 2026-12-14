import { test, expect } from '@playwright/test';

test('Server workspace persists relational data and never falls back to IndexedDB', async ({ page }) => {
  test.setTimeout(180000);
  let start = Date.now();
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
    if (!changed.contentHtml.includes('uncertain save') || changed.contentHtml.includes('offline draft'))
      throw new Error('Ambiguous save was not reconciled correctly');
    return [snapshot.notes.length, snapshot.attachments.length, snapshot.tasks.length,
      snapshot.projects.length, (await indexedDB.databases()).length];
  });
  console.log('WORKSPACE_CHECK counts', ...counts);
  expect(counts).toEqual([2,1,1,1,0]);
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
    await request('goals/'+remote.id,{method:'PATCH',version:remote.version,body:{title:'Concurrent'}});
    let conflict = false;
    try { await api.updateGoal(remote.id,{title:'Stale'}); } catch(e) { conflict = e.status===412; }
    const cells = state.databases[0].records[0].values;
    return [conflict,!Object.hasOwn(cells,'omitted') && Object.keys(values).every(k=>JSON.stringify(values[k])===JSON.stringify(cells[k])),
      state.tasks.some(t=>t.title==='Review'),state.goals[0].title,state.calendarEvents[0].title,state.focusSessions[0].title,
      state.learningTracks[0].modules[0].topics[0].title,state.learningSessions[0].durationMinutes,state.databases[0].name];
  });
  expect(persisted).toEqual([true,true,true,'Practice','Study','Read','Consensus',5,'Planning']);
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
  await page.route('**/api/v1/workspace/snapshot**', route => route.abort());
  await page.goto('/knowledge/graph');
  await expect(page.getByText(/Workspace unavailable/)).toBeVisible();
  expect(await page.evaluate(async () => (await indexedDB.databases()).length)).toBe(0);
  await page.unroute('**/api/v1/workspace/snapshot**');
  await page.getByRole('button',{name:'Retry'}).first().click();
  await expect(page.getByRole('heading',{name:'Knowledge Graph'}).first()).toBeVisible({timeout:60000});
  await page.getByRole('button',{name:'Lock Workspace',exact:true}).click();
  await expect(page).toHaveURL(/login/);
});
