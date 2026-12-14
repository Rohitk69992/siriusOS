import type { WorkspaceServiceContract } from '@/types/services';
import type { WorkspaceSnapshot, CustomDatabase, Note, LearningTrack, Task, Attachment } from '@/types/domain';
import type { WorkspacePreferences } from '@/types/settings';
import { useAuthStore } from '@/stores/useAuthStore';
import { extractLinkedNoteIdsFromHtml } from '@/utils/graph';
import { fields, type ServerLearningTrackRead } from './workspaceFields.generated';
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
let snapshot: WorkspaceSnapshot | undefined;
let generation = 0;
let writes = Promise.resolve();
let reuse = false;
const clear = () => {
  generation++;
  snapshot = undefined;
  versions.clear();
  conflicts.clear();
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
  const version = versions.get(path);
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

export async function serverSnapshot(signal?: AbortSignal, outline?: (tracks:TrackOutline[])=>void): Promise<WorkspaceSnapshot> {
  await writes;
  if (reuse && snapshot) {
    reuse = false;
    return snapshot;
  }
  const start = generation;
  const data = await request<WorkspaceSnapshot & { truncatedCollections: Collection[] }>(
    'workspace/snapshot?maxPerCollection=200&learningSummary=true', { signal });
  for (const key of data.truncatedCollections) {
    if (!Object.hasOwn(paths, key)) throw new Error('Unknown collection in server response.');
    Object.assign(data, { [key]: await loadCollection(key, signal) });
  }
  signal?.throwIfAborted();
  if (start !== generation) return serverSnapshot(signal, outline);
  data.databases.forEach(restoreCellPresence);
  const tracks = data.learningTracks as TrackOutline[];
  outline?.(tracks.map(t => ({...t, modules:[]})));
  for (const track of tracks) await hydrateTopics(track, signal);
  signal?.throwIfAborted();
  if (start !== generation) return serverSnapshot(signal, outline);
  for (const key of Object.keys(paths) as Collection[]) {
    for (const row of data[key]) remember(paths[key] + '/' + row.id, row as Versioned);
  }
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
          if (error instanceof WorkspaceError && error.status === 412) conflicts.add(url);
          throw error;
        });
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

async function updateDatabase(id: string, patch: Partial<CustomDatabase>) {
  if (!patch.records || patch.properties) return databases.update(id, patch);
  return serialized(async () => {
    const previous = snapshot?.databases.find(db => db.id === id);
    if (!previous || !patch.records) throw new Error('Reload the database first.');
    const path = 'databases/' + segment(id);
    const before = new Map(previous.records.map(row => [row.id, row]));
    const next = new Map(patch.records.map(row => [row.id, row]));
    const changes = patch.records.filter(row => JSON.stringify(row.values) !== JSON.stringify(before.get(row.id)?.values));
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
    return storeResult('databases', await request<CustomDatabase>(path));
  });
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
  async bulkImportResources(items) {
    let imported = 0, skippedDuplicates = 0;
    const urls = new Set(snapshot?.resources.map(row => row.normalizedUrl));
    for (const item of items) {
      if (urls.has(item.normalizedUrl)) { skippedDuplicates++; continue; }
      await resources.create(item);
      urls.add(item.normalizedUrl);
      imported++;
    }
    return {imported,skippedDuplicates};
  },
  async bulkImportNotes(items) {
    for (const item of items) await notes.create(noteBody(item));
    return {imported:items.length};
  },
};
