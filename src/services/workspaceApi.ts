import { useAuthStore } from '@/stores/useAuthStore';

declare const __SIRIUS_WORKSPACE_MODE__: string;

export class WorkspaceError extends Error {
  constructor(readonly status: number, message: string, readonly code?: string) {
    super(message);
  }
}

let session = new AbortController();
useAuthStore.subscribe((next, previous) => {
  if (!next.unlocked || next.currentSessionId !== previous.currentSessionId) {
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

export async function request<T>(path: string, opts: Options = {}): Promise<T> {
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
  const join = path.includes('?') ? '&' : '?';
  for (;;) {
    const page = await request<{ items: T[]; total: number }>(
      path + join + 'limit=100&offset=' + items.length, { signal });
    if (!Array.isArray(page.items) || !Number.isSafeInteger(page.total)) throw new Error('Invalid workspace page.');
    items.push(...page.items);
    if (items.length >= page.total) return items;
    if (!page.items.length) throw new Error('The workspace changed while loading. Reload to continue.');
  }
}
