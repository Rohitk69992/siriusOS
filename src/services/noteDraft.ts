import { useSyncExternalStore } from 'react';
import { useAuthStore } from '@/stores/useAuthStore';
import { WorkspaceError } from './workspaceApi';

type Field = 'title' | 'contentHtml';
type Draft = Partial<Record<Field,string>> & { failed?: boolean; conflict?: boolean };
let drafts = new Map<string,Draft>();
let recovery: {ownerId:string; items:Map<string,Draft>; until:number} | undefined;
let expiration: ReturnType<typeof setTimeout> | undefined;
const listeners = new Set<()=>void>();
const subscribe = (notify:()=>void) => {
  listeners.add(notify);
  return () => { listeners.delete(notify); };
};
const notify = () => listeners.forEach(fn=>fn());
export function useNoteDraft(id?:string) {
  return useSyncExternalStore(subscribe, () => id ? drafts.get(id) : undefined);
}

function warn(event:BeforeUnloadEvent) {
  if (drafts.size || recovery) event.preventDefault();
}
function replace(id:string, draft:Draft) {
  drafts = new Map(drafts);
  if (draft.title === undefined && draft.contentHtml === undefined) drafts.delete(id);
  else drafts.set(id,draft);
  if (drafts.size || recovery) window.addEventListener('beforeunload',warn);
  else window.removeEventListener('beforeunload',warn);
  notify();
}

export function discardRecovery() {
  clearTimeout(expiration);
  recovery = undefined;
  if (!drafts.size) window.removeEventListener('beforeunload',warn);
  notify();
}

export function useRecoveredDrafts() {
  const owner = useAuthStore(s => s.unlocked ? s.owner?.id : undefined);
  return useSyncExternalStore(subscribe, () => owner && recovery?.ownerId === owner &&
    recovery.until > Date.now() ? recovery.items : undefined);
}

export function hasNoteDraft(id: string) { return drafts.has(id); }

export function isCurrentDraft(id: string, draft?: Draft) {
  return !!draft && drafts.get(id) === draft;
}

export function discardNoteDraft(id: string) {
  replace(id, {});
}

export function hasStagedContent(id: string, html: string) {
  return drafts.get(id)?.contentHtml === html;
}

export function stageNoteContent(id:string, contentHtml:string) {
  if (useAuthStore.getState().unlocked) replace(id,{...drafts.get(id),contentHtml});
}

useAuthStore.subscribe((state,previous)=>{
  if (recovery && ((state.unlocked && recovery.ownerId !== state.owner?.id) ||
      (previous.unlocked && !state.unlocked))) discardRecovery();
  if (drafts.size && previous.unlocked && previous.owner?.id && !state.unlocked &&
      state.errorCode === 'session_expired') {
    recovery = {ownerId:previous.owner.id, items:drafts, until:Date.now()+300_000};
    expiration = setTimeout(discardRecovery,300_000);
  }
  if (drafts.size && (!state.unlocked || state.currentSessionId !== previous.currentSessionId)) {
    drafts = new Map();
    if (!recovery) window.removeEventListener('beforeunload',warn);
    notify();
  }
});

// Keep failures in session memory across route changes. A refreshed version must
// never turn a rejected autosave into an implicit overwrite.
export async function saveDraft<T>(id:string, field:Field, value:string, save:()=>Promise<T>) {
  const session = useAuthStore.getState().currentSessionId;
  if (!session || !useAuthStore.getState().unlocked) throw new Error('Workspace locked.');
  replace(id,{...drafts.get(id),[field]:value});
  if (drafts.get(id)?.conflict) throw new Error('Copy the unsaved text before reloading the server version.');
  try {
    const result = await save();
    const current = drafts.get(id);
    if (session === useAuthStore.getState().currentSessionId && current?.[field] === value) {
      const next = {...current};
      delete next[field];
      replace(id,next);
    }
    return result;
  } catch (error) {
    const current = drafts.get(id);
    if (current && session === useAuthStore.getState().currentSessionId) {
      const conflict = current.conflict || (error instanceof WorkspaceError && [409,412,428].includes(error.status));
      replace(id,{...current,failed:true,conflict});
    }
    throw error;
  }
}
