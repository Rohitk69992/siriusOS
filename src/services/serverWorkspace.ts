import type { WorkspaceServiceContract } from '@/types/services';
import type { WorkspaceSnapshot, CustomDatabase, Note, LearningTrack, Task, Attachment } from '@/types/domain';
import type { WorkspacePreferences } from '@/types/settings';
import { useAuthStore } from '@/stores/useAuthStore';
import { validateUploadFile } from '@/utils/filePolicy';
import { extractLinkedNoteIdsFromHtml } from '@/utils/graph';
import { fields, type ServerLearningTrackRead } from './workspaceFields.generated';
import { hasNoteDraft } from './noteDraft';
import { request, pages, WorkspaceError } from './workspaceApi';

type Collection = Exclude<keyof WorkspaceSnapshot, 'schemaVersion'>;
type Row = { id: string; version?: number };
type Versioned = { version?: number };
const paths: Record<Collection, string> = {
  resources: 'resources', notes: 'notes', tasks: 'tasks', tags: 'tags', projects: 'projects', goals: 'goals',
  attachments: 'attachments', inbox: 'inbox', learningTracks: 'learning/tracks', learningSessions: 'learning/sessions',
  focusSessions: 'focus/sessions', calendarEvents: 'calendar/events', databases: 'databases',
  savedViews: 'saved-views', activities: 'activity', collections: 'collections',
};

function payload(model: string, value: object): Record<string, unknown> {
  const allowed = fields[model];
  const result: Record<string, unknown> = {};
  for (const [key, item] of Object.entries(value)) {
    if (!Object.hasOwn(allowed, key) || item === undefined) continue;
    const nested = allowed[key];
    result[key] = !nested || item === null ? item
      : Array.isArray(item) ? item.map(child => payload(nested, child)) : payload(nested, item);
  }
  return result;
}

const segment = encodeURIComponent;
const versions = new Map<string, number>();
const conflicts = new Set<string>();
const conflictUpdates = new EventTarget();
export function observeConflicts(notify:()=>void) {
  conflictUpdates.addEventListener('change',notify);
  return () => conflictUpdates.removeEventListener('change',notify);
}
export const currentConflict = () => [...conflicts].find(path => !path.startsWith('notes/'));
export async function reviewConflict(path:string) {
  if (!conflicts.has(path)) throw new Error('No pending conflict.');
  const current = await request<Row & {title?:string;name?:string}>(path);
  if (!current.version || !path.endsWith('/' + current.id)) throw new Error('Check the server record.');
  return current;
}
export function releaseConflict(path:string, reviewed:Row) {
  return serialized(async () => {
    const latest = await reviewConflict(path);
    if (latest.version !== reviewed.version) throw new Error('Record changed again. Compare the latest version.');
    remember(path,latest);
    conflicts.delete(path);
    conflictUpdates.dispatchEvent(new Event('change'));
  });
}
// A background snapshot cannot advance the version a mounted editor is using.
const editing = new Map<string, number>();

export async function loadResource(id:string, signal:AbortSignal) {
  const path = 'resources/' + segment(id);
  const row = await request<WorkspaceSnapshot['resources'][number] & Versioned>(path, {signal});
  remember(path,row);
  return row;
}

export async function resourcePage(query:string, signal:AbortSignal) {
  const page = await request<{items:(WorkspaceSnapshot['resources'][number] & Versioned)[];total:number}>(
    'resources?' + query,{signal});
  for (const row of page.items) remember('resources/' + segment(row.id),row);
  return page;
}

export async function loadNote(id:string, signal:AbortSignal) {
  const path = 'notes/' + segment(id);
  const note = await request<Note & Versioned>(path, {signal});
  remember(path, note);
  return note;
}

export function bindNoteEditor(note: Note & Versioned) {
  const path = 'notes/' + segment(note.id);
  if (note.version && !editing.has(path)) editing.set(path, note.version);
  return () => {
    if (!conflicts.has(path) && !hasNoteDraft(note.id)) editing.delete(path);
  };
}

export async function acceptReviewedNote(reviewed: Note & Versioned, stillCurrent: () => boolean) {
  const path = 'notes/' + segment(reviewed.id);
  return serialized(async () => {
    const current = await request<Note & Versioned>(path);
    if (!stillCurrent() || !current.version || current.version !== reviewed.version || current.id !== reviewed.id)
      throw new WorkspaceError(412, 'Note changed again. Review the new server version.');
    editing.set(path, current.version);
    conflicts.delete(path);
    return storeResult('notes', current);
  });
}
let snapshot: WorkspaceSnapshot | undefined;
let generation = 0;
let writes = Promise.resolve();
let reuse = false;
let projected = false;
const clear = () => {
  generation++;
  snapshot = undefined;
  versions.clear();
  conflicts.clear();
  conflictUpdates.dispatchEvent(new Event('change'));
  editing.clear();
  reuse = false;
};
useAuthStore.subscribe((state, prev) => {
  if (!state.unlocked || state.currentSessionId !== prev.currentSessionId) clear();
});

function remember(path: string, item: Versioned) {
  if (item.version != null) versions.set(path, item.version);
}
function revision(path: string) {
  if (conflicts.has(path)) throw new WorkspaceError(412, 'Reload the server version before editing again.');
  const version = editing.get(path) ?? versions.get(path);
  if (!version) throw new Error('No current version. Reload the workspace before editing.');
  return version;
}
function serialized<T>(action: () => Promise<T>): Promise<T> {
  const session = useAuthStore.getState().currentSessionId;
  const run = writes.then(async () => {
    if (!session || session !== useAuthStore.getState().currentSessionId) throw new Error('Session changed.');
    generation++;
    reuse = false;
    try { return await action(); } finally { generation++; }
  });
  writes = run.then(() => undefined, () => undefined);
  return run;
}

async function loadCollection(key: Collection, signal?: AbortSignal): Promise<Row[]> {
  const path = paths[key];
  if (key === 'learningTracks') return pages<Row>(path + '?includeArchived=true&summary=true', signal);
  if (key === 'savedViews') return request<Row[]>(path, { signal });
  if (key === 'tags') return request<Row[]>(path, { signal });
  const archived = ['resources','notes','inbox','collections','tasks','learningTracks','projects',
    'goals','attachments','databases'].includes(key);
  const rows = await pages<Row>(path + (archived ? '?includeArchived=true' : ''), signal);
  if (key === 'notes' || key === 'databases') {
    for (let i = 0; i < rows.length; i += 4) {
      const details = await Promise.all(rows.slice(i, i+4).map(row => request<Row>(path + '/' + segment(row.id), { signal })));
      rows.splice(i, details.length, ...details);
    }
  }
  return rows;
}

function restoreCellPresence(db:CustomDatabase) {
  for (const record of db.records) {
    const row = record as typeof record & {missingKeys?:string[];emptyTextKeys?:string[]};
    for (const key of row.missingKeys ?? []) delete row.values[key];
    for (const key of row.emptyTextKeys ?? []) {
      if (Object.hasOwn(row.values,key)) row.values[key] = '';
    }
  }
}

export type TrackOutline = LearningTrack & Required<Pick<ServerLearningTrackRead,'totalTopics'|'completedTopics'>>;

async function hydrateTopics(track: TrackOutline, signal?: AbortSignal) {
  if (!track.totalTopics) return;
  const topics = await pages<LearningTrack['modules'][number]['topics'][number]>(
    'learning/tracks/' + segment(track.id) + '/topics', signal);
  const modules = new Map(track.modules.map(m => [m.id, m]));
  if (topics.length !== track.totalTopics || new Set(topics.map(t=>t.id)).size !== topics.length)
    throw new Error('Track changed while loading. Refresh before editing.');
  for (const topic of topics) {
    const parent = modules.get(topic.moduleId);
    if (!parent || topic.trackId !== track.id) throw new Error('Inconsistent learning data. Refresh before editing.');
    parent.topics.push(topic);
  }
}

// Compatibility consumers still need complete lists for their own selectors.
// No route automatically opts into the full export contract.
const dependencies: Record<string,Collection[]> = {
  '/':['attachments','projects','tasks','learningTracks','goals','calendarEvents','focusSessions'],
  '/inbox':['resources','inbox'],
  '/today':['learningTracks','tasks','calendarEvents'],
  '/favorites':['notes','resources','attachments','projects'],
  '/activity':['activities'],
  '/knowledge/vault':['projects','savedViews'],
  '/knowledge/vault/detail':['projects'],
  '/knowledge/library':['attachments'],
  '/knowledge/databases':['attachments','projects'],
  '/learning':['learningTracks','learningSessions'],
  '/learning/skills':['learningTracks'],
  '/learning/revision':['learningTracks','resources','notes'],
  '/learning/goals':['projects','tasks','goals'],
  '/execution/calendar':['tasks','projects','goals','calendarEvents','learningTracks'],
  '/execution/focus':['tasks','focusSessions','learningTracks'],
  '/execution/tasks':['projects','goals','tasks','savedViews','learningTracks'],
  '/execution/projects':['projects','tasks'],
  '/execution/projects/detail':['projects','tasks','resources','notes','goals','learningTracks'],
  '/insights/analytics':['activities','focusSessions','learningSessions','learningTracks','projects','resources','tasks'],
  '/system/storage':['resources'],
  '/system/import-export':['resources'],
};
const topicConsumers = new Set(['/today','/learning/revision','/learning/skills','/execution/tasks',
  '/execution/calendar','/execution/focus','/execution/projects/detail']);

export async function serverSnapshot(signal?: AbortSignal, scope?:string): Promise<WorkspaceSnapshot> {
  const overview = !!scope;
  const needed = new Set<Collection>(['collections','tags',...(dependencies[scope ?? ''] ?? [])]);
  if (scope?.startsWith('/insights/review/')) {
    needed.add('projects');
    needed.add('tasks');
    needed.add('learningSessions');
  }
  await writes;
  if (reuse && snapshot && !overview && !projected) {
    reuse = false;
    return snapshot;
  }
  const start = generation;
  const data = await request<WorkspaceSnapshot & { truncatedCollections: Collection[] }>(
    'workspace/snapshot?maxPerCollection=' + (overview ? 40 : 200) + '&learningSummary=true&overview=' + overview, { signal });
  if (scope && needed.has('resources')) data.resources = await pages('resources?includeArchived=true',signal);
  if (scope && needed.has('notes')) {
    data.notes = scope === '/execution/projects/detail'
      ? await loadCollection('notes',signal) as Note[]
      : await pages<Note>('notes?includeArchived=true',signal);
  }
  for (const key of data.truncatedCollections) {
    if (!Object.hasOwn(paths, key)) throw new Error('Unknown collection in server response.');
    if (!scope || needed.has(key)) Object.assign(data, { [key]: await loadCollection(key, signal) });
  }
  signal?.throwIfAborted();
  if (start !== generation) return serverSnapshot(signal, scope);
  data.databases.forEach(restoreCellPresence);
  const tracks = data.learningTracks as TrackOutline[];
  if (!scope || topicConsumers.has(scope)) for (const track of tracks) await hydrateTopics(track, signal);
  signal?.throwIfAborted();
  if (start !== generation) return serverSnapshot(signal, scope);
  for (const key of Object.keys(paths) as Collection[]) {
    for (const row of data[key]) remember(paths[key] + '/' + row.id, row as Versioned);
  }
  projected = overview;
  reuse = false;
  snapshot = data;
  return data;
}

function storeResult<T extends Row>(key: Collection, row: T) {
  if (key === 'databases') restoreCellPresence(row as unknown as CustomDatabase);
  remember(paths[key] + '/' + row.id, row);
  if (snapshot) {
    const rows = snapshot[key] as Row[];
    snapshot = { ...snapshot, [key]: rows.some(r => r.id === row.id)
      ? rows.map(r => r.id === row.id ? row : r) : [row, ...rows] };
    reuse = true;
  }
  return row;
}

function crud<K extends Collection>(key: K, model: string) {
  type Entity = WorkspaceSnapshot[K][number] & Row;
  const path = paths[key];
  return {
    create: (input: object) => serialized(async () => {
      const row = await request<Entity>(path, { method: 'POST', body: payload(model + 'Create', input),
        key: ['resources','focusSessions','learningSessions'].includes(key) ? crypto.randomUUID() : undefined });
      return storeResult(key, row);
    }),
    update: (id: string, patch: object) => serialized(async () => {
      const url = path + '/' + segment(id);
      const row = await request<Entity>(url, { method: 'PATCH', version: revision(url),
        body: payload(model + 'Update', patch) }).catch(error => {
          if (error instanceof WorkspaceError && error.status === 412) {
            conflicts.add(url);
            conflictUpdates.dispatchEvent(new Event('change'));
          }
          throw error;
        });
      if (editing.has(url) && row.version) editing.set(url, row.version);
      return storeResult(key, row);
    }),
    remove: (id: string) => serialized(async () => {
      const url = path + '/' + segment(id);
      const row = await request<Entity | undefined>(url, { method: 'DELETE',
        version: key === 'tags' || key === 'savedViews' ? undefined : revision(url) });
      if (row?.version) remember(url, row);
    }),
  };
}

export function convertInbox(input: {id:string; targetType:'task'|'resource'|'note';
  collectionId?:string|null; url?:string; dueDate?:string; scheduledDate?:string}) {
  const {id, ...body} = input;
  return serialized(async () => request<{convertedId:string}>('inbox/' + segment(id) + '/convert', {
    method:'POST', body, key:crypto.randomUUID(),
  }));
}

const inbox = crud('inbox','Inbox');
const resources = crud('resources','Resource');
const collections = crud('collections','Collection');
const tags = crud('tags','Tag');
const notes = crud('notes','Note');
const files = crud('attachments','AttachmentMetadata');
const tasks = crud('tasks','Task');
const projects = crud('projects','Project');
const tracks = crud('learningTracks','LearningTrack');
const goals = crud('goals','Goal');
const calendar = crud('calendarEvents','CalendarEvent');
const databases = crud('databases','CustomDatabase');
const views = crud('savedViews','SavedCustomView');

function noteBody(input: Partial<Note>) {
  if (input.contentHtml === undefined) return input;
  return { ...input, linkedNoteIds: input.linkedNoteIds ?? extractLinkedNoteIdsFromHtml(input.contentHtml) };
}

export async function databaseOutlines(signal: AbortSignal) {
  const rows = await pages<Omit<CustomDatabase,'records'> & {version:number;recordCount:number}>('databases',signal);
  signal.throwIfAborted();
  return rows.map(row => {
    remember('databases/' + segment(row.id),row);
    return {...row, records:[] as CustomDatabase['records']};
  });
}

export async function databasePage(db:CustomDatabase, query:string, signal:AbortSignal) {
  const result = await request<{items:CustomDatabase['records'];total:number}>(
    'databases/' + segment(db.id) + '/records?' + query,{signal});
  restoreCellPresence({...db,records:result.items});
  return result;
}

// Only compare the rows actually shown to the editor. Off-page rows never
// participate in deletion detection or in a replacement payload.
export function updateDatabasePage(previous:CustomDatabase & Versioned, patch:Partial<CustomDatabase>) {
  if (!patch.properties && patch.records) return serialized(() => writeRecords(previous, patch.records!));
  return serialized(() => request('databases/' + segment(previous.id), {
    method:'PATCH', version:previous.version, body:payload('CustomDatabaseUpdate',patch),
  }));
}

async function updateDatabase(id: string, patch: Partial<CustomDatabase>) {
  if (!patch.records || patch.properties) return databases.update(id, patch);
  return serialized(async () => {
    const previous = snapshot?.databases.find(db => db.id === id);
    if (!previous || !patch.records) throw new Error('Reload the database first.');
    await writeRecords(previous, patch.records);
    return storeResult('databases', await request<CustomDatabase>('databases/' + segment(id)));
  });
}

async function writeRecords(previous: CustomDatabase, records: CustomDatabase['records']) {
  const path = 'databases/' + segment(previous.id);
  const before = new Map(previous.records.map(row => [row.id, row]));
  const next = new Map(records.map(row => [row.id, row]));
  const changes = records.filter(row => JSON.stringify(row.values) !== JSON.stringify(before.get(row.id)?.values));
  const removed = previous.records.filter(row => !next.has(row.id));
  if (changes.length + removed.length > 1) throw new Error('Save one record at a time to prevent partial updates.');
  for (const row of [...changes, ...removed]) {
    const original = before.get(row.id) as Versioned | undefined;
    const method = !original ? 'POST' : next.has(row.id) ? 'PATCH' : 'DELETE';
    if (original && !original.version) throw new Error('Missing record version.');
    await request(path + '/records' + (original ? '/' + segment(row.id) : ''), {
      method, version: original?.version,
      body: method === 'DELETE' ? undefined : payload(method === 'POST' ? 'DatabaseRecordCreate' : 'DatabaseRecordUpdate', row),
    });
  }
}

async function updateTrack(id: string, patch: Partial<LearningTrack>) {
  const previous = snapshot?.learningTracks.find(t => t.id === id);
  const oldTopics = new Map(previous?.modules.flatMap(m => m.topics.map(t => [t.id,t] as const)));
  for (const topic of patch.modules?.flatMap(m => m.topics) ?? []) {
    const old = oldTopics.get(topic.id);
    if (old && topic.revisionHistory.length > old.revisionHistory.length) {
      const latest = topic.revisionHistory[0];
      const version = (old as Versioned).version;
      if (!version) throw new Error('Reload the topic before recording a revision.');
      return serialized(async () => {
        await request('revisions/' + segment(topic.id) + '/attempts', { method: 'POST', version,
          body: { confidence: latest.confidence, notes: latest.notes }, key: crypto.randomUUID() });
        return storeResult('learningTracks', await request<LearningTrack>('learning/tracks/' + segment(id)));
      });
    }
  }
  return tracks.update(id, patch);
}

export type TrashRow = Row & {entityType:string; title:string; deletedAt:string};
export async function serverTrash(signal?: AbortSignal) {
  const rows = await pages<TrashRow>('trash', signal);
  for (const row of rows) remember('trash/' + row.entityType + '/' + row.id, row);
  return rows;
}
function trashMutation(type: string, id: string, restore: boolean) {
  return serialized(async () => {
    const base = 'trash/' + segment(type) + '/' + segment(id);
    await request(base + (restore ? '/restore' : ''), { method: restore ? 'POST' : 'DELETE', version: revision(base) });
  });
}
async function administrativeOnly(): Promise<never> {
  throw new Error('Server backup, recovery and reset require the administrative tools.');
}

export const serverWorkspace: WorkspaceServiceContract = {
  getSnapshot: serverSnapshot,
  async getPreferences() {
    const prefs = await request<WorkspacePreferences & Versioned>('preferences');
    remember('preferences', prefs);
    return prefs;
  },
  updatePreferences: patch => serialized(async () => {
    const prefs = await request<WorkspacePreferences & Versioned>('preferences', {method:'PATCH',
      version:revision('preferences'), body:payload('WorkspacePreferencesUpdate',patch)});
    remember('preferences', prefs);
    return prefs;
  }),
  resetWorkspace: administrativeOnly,
  createInboxItem: inbox.create, updateInboxItem: inbox.update, softDeleteInboxItem: inbox.remove,
  createResource: resources.create, updateResource: resources.update, softDeleteResource: resources.remove,
  createCollection: collections.create, updateCollection: collections.update, softDeleteCollection: collections.remove,
  createTag: (name,color) => tags.create({name,color}), deleteTag: tags.remove,
  createNote: input => notes.create(noteBody(input)),
  updateNote: (id, patch, options) => notes.update(id, {...noteBody(patch), ...options}),
  softDeleteNote: notes.remove,
  uploadFile: (file, options) => serialized(async () => {
    const policy = validateUploadFile(file);
    if (!policy.valid) {
      throw new Error(policy.reason);
    }
    const form = new FormData();
    form.append('file',file);
    if (options?.collectionId) form.append('collectionId',options.collectionId);
    if (options?.tagIds) form.append('tagIds',JSON.stringify(options.tagIds));
    const row = await request<Attachment>('attachments/upload',{method:'POST',body:form,key:crypto.randomUUID()});
    const duplicateOf = snapshot?.attachments.find(other => other.contentHash === row.contentHash);
    return {attachment:storeResult('attachments',row),duplicateOf};
  }),
  updateAttachment: files.update, softDeleteAttachment: files.remove,
  getAttachmentBlob: id => request<Blob>('attachments/' + segment(id) + '/content',{binary:true}),
  createTask: tasks.create, updateTask: tasks.update, softDeleteTask: tasks.remove,
  runRecurrenceCheck: referenceDate => serialized(async () => {
    const result = await request<{generatedTasks:Task[]}>('tasks/recurrence-check',
      {method:'POST',body:{referenceDate},key:crypto.randomUUID()});
    return result.generatedTasks;
  }),
  createProject: projects.create, updateProject: projects.update, softDeleteProject: projects.remove,
  createLearningTrack: tracks.create, updateLearningTrack: updateTrack, softDeleteLearningTrack: tracks.remove,
  createLearningSession: crud('learningSessions','LearningSession').create,
  createGoal: goals.create, updateGoal: goals.update, softDeleteGoal: goals.remove,
  createCalendarEvent: calendar.create, updateCalendarEvent: calendar.update, softDeleteCalendarEvent: calendar.remove,
  recordFocusSession: crud('focusSessions','FocusSession').create,
  createDatabase: databases.create, updateDatabase, softDeleteDatabase: databases.remove,
  saveCustomView: views.create, deleteCustomView: views.remove,
  logActivity: input => request('activity/events',{method:'POST',body:payload('ActivityEventCreate',input)}),
  restoreEntity: (type,id) => trashMutation(type,id,true),
  permanentlyDeleteEntity: (type,id) => trashMutation(type,id,false),
  emptyTrash: () => serialized(async () => {
    const result = await request<{skippedAttachmentsCount:number}>('trash/empty',{method:'POST',body:{}});
    if (result.skippedAttachmentsCount) throw new Error('Files require individual confirmation in Trash.');
  }),
  exportBackupArchive: administrativeOnly, parseBackupArchive: administrativeOnly, restoreBackupArchive: administrativeOnly,
  bulkImportResources: items => importBatch('resources', items.map(item => payload('ResourceCreate', item))),
  bulkImportNotes: items => importBatch('notes', items.map(item => payload('NoteCreate', noteBody(item)))),
};

function importBatch(kind: 'resources' | 'notes', items: object[]) {
  return serialized(async () => {
    if (!items.length || items.length > 100)
      throw new Error('Select 1–100 records per atomic import. No records were sent.');
    const body = { kind, items };
    // A repeated submission, even after reload, reuses the same operation
    // during the server replay window. No private payload is stored locally.
    const hash = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(JSON.stringify(body)));
    const key = Array.from(new Uint8Array(hash), b => b.toString(16).padStart(2, '0')).join('');
    return request<{imported: number; skippedDuplicates: number}>('imports/batch', {
      method: 'POST', body, key,
    });
  });
}
