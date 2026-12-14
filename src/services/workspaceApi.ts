import { useAuthStore } from '@/stores/useAuthStore';

declare const __SIRIUS_WORKSPACE_MODE__: string;

export class WorkspaceError extends Error {
  constructor(readonly status: number, message: string, readonly code?: string) {
    super(message);
  }
}

// Only request fingerprints and operation IDs live here, never request
// content. Ambiguous, non-replayable creates need an explicit human check.
type Uncertain = {fingerprint?:string; key?:string; since:number};
const uncertain = new Map<string,Uncertain>();
const changes = new EventTarget();
export const observeOutcomes = (notify:()=>void) => {
  changes.addEventListener('change',notify);
  return () => changes.removeEventListener('change',notify);
};
export const firstUnknown = () => uncertain.keys().next().value;
export function resolveOutcome(path:string) {
  uncertain.delete(path);
  changes.dispatchEvent(new Event('change'));
}

let session = new AbortController();
useAuthStore.subscribe((next, previous) => {
  if (!next.unlocked || next.currentSessionId !== previous.currentSessionId) {
    uncertain.clear();
    changes.dispatchEvent(new Event('change'));
    session.abort();
    session = new AbortController();
  }
});

interface Options {
  method?: 'POST' | 'PATCH' | 'DELETE';
  body?: unknown;
  version?: number;
  key?: string;
  signal?: AbortSignal;
  binary?: boolean;
}

// Keep the slot until response decoding finishes. Session cancellation also
// removes queued work so it cannot run after a later unlock.
const maxConcurrent = 6;
let running = 0;
const waiting = new Set<() => void>();

async function acquire(signal: AbortSignal) {
  signal.throwIfAborted();
  if (running < maxConcurrent) {
    running++;
    return;
  }
  await new Promise<void>((resolve,reject) => {
    const admit = () => {
      waiting.delete(admit);
      signal.removeEventListener('abort',cancel);
      resolve();
    };
    const cancel = () => {
      waiting.delete(admit);
      reject(signal.reason);
    };
    waiting.add(admit);
    signal.addEventListener('abort',cancel,{once:true});
  });
}

export async function request<T>(path: string, opts: Options = {}): Promise<T> {
  const signal = opts.signal ? AbortSignal.any([session.signal,opts.signal]) : session.signal;
  await acquire(signal);
  try {
    signal.throwIfAborted();
    if (opts.method !== 'POST' || path.startsWith('auth/')) return await perform<T>(path,opts);
    const pending = uncertain.get(path);
    const replayable = opts.key && !(opts.body instanceof FormData);
    const fingerprint = replayable ? Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',
      new TextEncoder().encode(JSON.stringify([opts.version,opts.body]))))).join(',') : undefined;
    signal.throwIfAborted();
    // One hour is the shortest supported backend replay lifetime.
    if (pending && (!fingerprint || fingerprint !== pending.fingerprint || !pending.key ||
        Date.now() - pending.since >= 55*60_000)) {
      throw new WorkspaceError(409,'Check the previous operation on the server before creating another record.');
    }
    const identity = pending ?? {key:opts.key,fingerprint,since:Date.now()};
    try {
      const result = await perform<T>(path,{...opts,key:identity.key});
      if (pending && uncertain.get(path) === pending) resolveOutcome(path);
      return result;
    } catch (error) {
      if (!signal.aborted && (!(error instanceof WorkspaceError) || !error.status || error.status >= 500)) {
        uncertain.set(path,identity);
        changes.dispatchEvent(new Event('change'));
      }
      throw error;
    }
  } finally {
    const next = waiting.values().next().value;
    if (next) next();
    else running--;
  }
}

async function perform<T>(path: string, opts: Options): Promise<T> {
  if (__SIRIUS_WORKSPACE_MODE__ === 'server-review' && opts.method)
    throw new WorkspaceError(403, 'Readback only. Changes require cutover approval.');
  const auth = useAuthStore.getState();
  if (!auth.unlocked || !auth.currentSessionId || (opts.method && !auth.csrfToken)) {
    throw new WorkspaceError(401, 'Unlock your workspace before continuing.');
  }
  const headers = new Headers({ 'X-Sirius-Workspace': __SIRIUS_WORKSPACE_MODE__ });
  if (opts.method && auth.csrfToken) headers.set('X-CSRF-Token', auth.csrfToken);
  if (opts.version !== undefined) headers.set('If-Match', '"' + opts.version + '"');
  if (opts.key) headers.set('Idempotency-Key', opts.key);
  const multipart = opts.body instanceof FormData;
  if (opts.body !== undefined && !multipart) headers.set('Content-Type', 'application/json');
  const signal = AbortSignal.any([session.signal, AbortSignal.timeout(multipart ? 120000 : 30000),
    ...(opts.signal ? [opts.signal] : [])]);
  const body = opts.body instanceof FormData ? opts.body : JSON.stringify(opts.body);
  const send = () => fetch('/api/v1/' + path, {
      method: opts.method ?? 'GET', headers, credentials: 'same-origin', cache: 'no-store',
      redirect: 'error', signal, body,
    });
  let response: Response;
  try {
    response = await send().catch(error=>{
      signal.throwIfAborted();
      if (!opts.key) throw error;
      // A single retry of this exact operation shares its key, timeout and session.
      return send();
    });
  } catch {
    signal.throwIfAborted();
    throw new WorkspaceError(0, opts.method
      ? 'Connection lost. Refresh and verify the change before retrying.'
      : 'Workspace server unavailable. Check the local services and retry.');
  }
  signal.throwIfAborted();
  if (!response.ok) {
    const error = await response.json().catch(() => null);
    signal.throwIfAborted();
    if (response.status === 401) auth.handleSessionExpired();
    const message = error?.code === 'domain_conflict' && typeof error.detail === 'string'
      ? error.detail
      : [409, 412, 428].includes(response.status)
      ? 'This change conflicts with the server. Keep your draft and reload the current version.'
      : response.status === 429 ? 'Too many requests. Wait before retrying.'
      : response.status >= 500 ? 'Workspace service unavailable. Verify the result before retrying.'
      : typeof error?.detail === 'string' ? error.detail : 'Workspace request rejected (' + response.status + ').';
    throw new WorkspaceError(response.status, message, error?.code);
  }
  if (response.status === 204) return undefined as T;
  const result = opts.binary ? await response.blob() : await response.json();
  signal.throwIfAborted();
  return result as T;
}

export async function pages<T>(path: string, signal?: AbortSignal): Promise<T[]> {
  const items: T[] = [];
  const ids = new Set<string>();
  let expected: number | undefined;
  const join = path.includes('?') ? '&' : '?';
  for (;;) {
    const page = await request<{ items: T[]; total: number }>(
      path + join + 'limit=100&offset=' + items.length, { signal });
    if (!Array.isArray(page.items) || !Number.isSafeInteger(page.total)) throw new Error('Invalid workspace page.');
    expected ??= page.total;
    if (page.total !== expected || items.length + page.items.length > expected)
      throw new Error('Collection changed during paging. Refresh before continuing.');
    for (const item of page.items) {
      const row = item as {id?:string;entityType?:string};
      if (!row.id) continue;
      const identity = (row.entityType ?? '') + '/' + row.id;
      if (ids.has(identity)) throw new Error('Overlapping pages. Refresh before continuing.');
      ids.add(identity);
    }
    items.push(...page.items);
    if (items.length >= page.total) return items;
    if (!page.items.length) throw new Error('The workspace changed while loading. Reload to continue.');
  }
}
