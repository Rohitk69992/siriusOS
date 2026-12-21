import { create } from 'zustand';
import {
  AuthApiError,
  changeOwnerPassword,
  getAuthStatus,
  getCsrfToken,
  logoutAllOwnerSessions,
  logoutOwnerSession,
  revokeOwnerSession,
  setupOwnerAccount,
  unlockOwnerSession,
  type ChangePasswordPayload,
  type OwnerIdentityDto,
  type SetupOwnerPayload,
} from '@/services/auth/authApi';
import {
  DEFAULT_PASSWORD_POLICY,
  type PasswordPolicyConstraints,
} from '@/services/auth/passwordPolicy';
import { useFocusStore } from '@/stores/useFocusStore';

export type AuthBroadcastEvent =
  | { type: 'locked'; reason?: 'logout' | 'logout_all' | 'password_changed' | 'session_expired'; message?: string }
  | { type: 'unlocked' };

const AUTH_CHANNEL_NAME = 'siriusos.auth';

export function broadcastAuthEvent(event: AuthBroadcastEvent): void {
  if (typeof window === 'undefined' || typeof window.BroadcastChannel !== 'function') {
    return;
  }
  try {
    const channel = new window.BroadcastChannel(AUTH_CHANNEL_NAME);
    // Broadcast only coarse non-secret coordination signals; never send tokens or credentials.
    channel.postMessage(event);
    channel.close();
  } catch {
    // Ignore channel errors in restricted frames or environments
  }
}

export function subscribeAuthBroadcast(onEvent: (event: AuthBroadcastEvent) => void): () => void {
  if (typeof window === 'undefined' || typeof window.BroadcastChannel !== 'function') {
    return () => {};
  }
  try {
    const channel = new window.BroadcastChannel(AUTH_CHANNEL_NAME);
    const handler = (ev: MessageEvent<unknown>) => {
      const data = ev.data as Partial<AuthBroadcastEvent> | null;
      if (!data || (data.type !== 'locked' && data.type !== 'unlocked')) {
        return;
      }
      onEvent(data as AuthBroadcastEvent);
    };
    channel.addEventListener('message', handler);
    return () => {
      channel.removeEventListener('message', handler);
      channel.close();
    };
  } catch {
    return () => {};
  }
}

export interface AuthState {
  unlocked: boolean;
  statusLoaded: boolean;
  isInitializing: boolean;
  initialized: boolean;
  setupAvailable: boolean;
  passwordPolicy: PasswordPolicyConstraints;
  owner: OwnerIdentityDto | null;
  currentSessionId: string | null;
  sessionExpiresAt: string | null;
  idleTimeoutSeconds: number | null;
  csrfToken: string | null;
  isVerifying: boolean;
  logoutRevocationPending: boolean;
  error: string | null;
  errorCode: string | null;
  retryAfterSeconds: number | null;
  initializeAuth: (force?: boolean) => Promise<void>;
  completeSetup: (payload: SetupOwnerPayload) => Promise<boolean>;
  unlock: (password: string) => Promise<boolean>;
  logout: () => Promise<boolean>;
  retryServerLogout: () => Promise<boolean>;
  logoutAll: () => Promise<number>;
  changePassword: (payload: ChangePasswordPayload) => Promise<boolean>;
  setCsrfToken: (token: string | null) => void;
  handleSessionExpired: (message?: string) => void;
  applyExternalLock: (reason?: string, message?: string) => void;
  clearError: () => void;
}

const LOGOUT_INTENT = 'siriusos.logoutPending';
const LOGOUT_COOKIE = 'siriusos_lock';
let logoutTarget: string | null = null;
function readLogoutTarget(): string | null {
  try {
    const record = document.cookie.split('; ').find(part => part.startsWith(LOGOUT_COOKIE + '='));
    const target = record?.slice(LOGOUT_COOKIE.length + 1);
    if (target && target !== '1') return target;
  } catch { /* Try the independently persisted public session identifier. */ }
  try { return localStorage.getItem(LOGOUT_INTENT + '.target') || logoutTarget; }
  catch { return logoutTarget; }
}
function pendingLogout() {
  try {
    if (document.cookie.split('; ').some(part => part.startsWith(LOGOUT_COOKIE + '='))) return true;
    if (localStorage.getItem(LOGOUT_INTENT) !== null) return true;
    // Reads can succeed while writes fail (quota or browser policy).
    const probe = LOGOUT_INTENT + '.probe';
    localStorage.setItem(probe, '1');
    const writable = localStorage.getItem(probe) === '1';
    localStorage.removeItem(probe);
    return !writable;
  } catch {
    return true;
  }
}
function markLogout(pending: boolean) {
  try {
    if (pending) {
      localStorage.setItem(LOGOUT_INTENT, '1');
      if (logoutTarget) localStorage.setItem(LOGOUT_INTENT + '.target', logoutTarget);
    } else {
      localStorage.removeItem(LOGOUT_INTENT);
      localStorage.removeItem(LOGOUT_INTENT + '.target');
    }
  } catch {
    // Restoration probes storage independently on every initialization.
  }
  if (!pending) logoutTarget = null;
  try {
    // This cookie can only request a local lock. It conveys no authority.
    document.cookie = LOGOUT_COOKIE + '=' + (logoutTarget || '1') + '; Path=/; SameSite=Strict; Max-Age=' +
      (pending ? '31536000' : '0') + (location.protocol === 'https:' ? '; Secure' : '');
  } catch {
    // Storage probes still fail closed when browser persistence is denied.
  }
}

let inFlightInitPromise: Promise<void> | null = null;

function extractErrorFields(err: unknown): {
  message: string;
  code: string;
  status: number | null;
  retryAfterSeconds: number | null;
} {
  if (err instanceof AuthApiError) {
    return {
      message: err.message,
      code: err.code,
      status: err.status,
      retryAfterSeconds: err.retryAfterSeconds,
    };
  }
  return {
    message: err instanceof Error ? err.message : 'Authentication request failed.',
    code: 'unexpected_auth_error',
    status: null,
    retryAfterSeconds: null,
  };
}

function isAlreadySignedOutError(err: unknown): boolean {
  if (!(err instanceof AuthApiError)) return false;
  return err.status === 401 || err.code === 'session_expired' || err.code === 'session_invalid';
}

export const useAuthStore = create<AuthState>()((set, get) => ({
  unlocked: false,
  statusLoaded: false,
  isInitializing: false,
  initialized: false,
  setupAvailable: false,
  passwordPolicy: DEFAULT_PASSWORD_POLICY,
  owner: null,
  currentSessionId: null,
  sessionExpiresAt: null,
  idleTimeoutSeconds: null,
  csrfToken: null,
  isVerifying: false,
  logoutRevocationPending: pendingLogout(),
  error: null,
  errorCode: null,
  retryAfterSeconds: null,

  initializeAuth: async (force = false) => {
    if (inFlightInitPromise && !force) {
      return inFlightInitPromise;
    }

    const run: Promise<void> = (async () => {
      set({ isInitializing: true });
      try {
        const status = await getAuthStatus();
        const revocationPending = pendingLogout() || get().logoutRevocationPending;
        if (!status.authenticated) markLogout(false);

        // If a prior logout could not be confirmed with the server, do NOT silently re-unlock
        // the UI on a stale session cookie; remain locked and preserve the retry warning.
        if (revocationPending && status.authenticated) {
          set({
            unlocked: false,
            statusLoaded: true,
            isInitializing: false,
            initialized: status.initialized,
            setupAvailable: status.setup_available,
            passwordPolicy: {
              minLength: status.password_policy.min_length,
              maxLength: status.password_policy.max_length,
            },
            owner: null,
            currentSessionId: null,
            sessionExpiresAt: null,
            idleTimeoutSeconds: status.idle_timeout_seconds,
            csrfToken: null,
            logoutRevocationPending: true,
            error:
              get().error ??
              'Workspace locked locally, but the server session is still active. Retry server lockout.',
            errorCode: 'logout_revocation_pending',
            retryAfterSeconds: null,
          });
          return;
        }

        let nextCsrfToken: string | null = get().csrfToken;
        if (status.authenticated && !nextCsrfToken) {
          try {
            const csrf = await getCsrfToken();
            if (csrf.authenticated) {
              nextCsrfToken = csrf.csrf_token;
            }
          } catch {
            nextCsrfToken = null;
          }
        } else if (!status.authenticated) {
          nextCsrfToken = null;
        }

        if (status.authenticated && (pendingLogout() || get().logoutRevocationPending)) {
          set({ isInitializing: false, unlocked: false, logoutRevocationPending: true });
          return;
        }
        const currentErrorCode = get().errorCode;
        const shouldClearAvailabilityError =
          currentErrorCode === 'backend_unavailable' ||
          currentErrorCode === 'database_unavailable' ||
          (revocationPending && !status.authenticated);

        set({
          unlocked: status.authenticated,
          statusLoaded: true,
          isInitializing: false,
          initialized: status.initialized,
          setupAvailable: status.setup_available,
          passwordPolicy: {
            minLength: status.password_policy.min_length,
            maxLength: status.password_policy.max_length,
          },
          owner: status.owner,
          currentSessionId: status.current_session_id,
          sessionExpiresAt: status.session_expires_at,
          idleTimeoutSeconds: status.idle_timeout_seconds,
          csrfToken: nextCsrfToken,
          logoutRevocationPending: false,
          ...(shouldClearAvailabilityError
            ? { error: null, errorCode: null, retryAfterSeconds: null }
            : {}),
        });
      } catch (err) {
        const info = extractErrorFields(err);
        set({
          unlocked: false,
          statusLoaded: true,
          isInitializing: false,
          owner: null,
          currentSessionId: null,
          sessionExpiresAt: null,
          csrfToken: null,
          error: info.message,
          errorCode: info.code,
          retryAfterSeconds: info.retryAfterSeconds,
        });
      }
    })();

    inFlightInitPromise = run;
    void run.finally(() => {
      if (inFlightInitPromise === run) {
        inFlightInitPromise = null;
      }
    });
    return run;
  },

  completeSetup: async (payload: SetupOwnerPayload) => {
    set({ isVerifying: true, error: null, errorCode: null, retryAfterSeconds: null });
    try {
      const res = await setupOwnerAccount(payload);
      markLogout(false);
      set({
        isVerifying: false,
        initialized: res.initialized,
        setupAvailable: res.setup_available,
        unlocked: false,
        csrfToken: null,
        logoutRevocationPending: false,
        error: null,
        errorCode: null,
        retryAfterSeconds: null,
      });
      return true;
    } catch (err) {
      const info = extractErrorFields(err);
      set({
        isVerifying: false,
        error: info.message,
        errorCode: info.code,
        retryAfterSeconds: info.retryAfterSeconds,
      });
      if (info.code === 'owner_already_exists' || info.code === 'setup_forbidden') {
        await get().initializeAuth(true);
      }
      return false;
    }
  },

  unlock: async (password: string) => {
    // Reconcile the previous session before replacing its HttpOnly cookie.
    if (get().logoutRevocationPending && readLogoutTarget() && !(await get().retryServerLogout())) return false;
    set({
      isVerifying: true,
      logoutRevocationPending: false,
      error: null,
      errorCode: null,
      retryAfterSeconds: null,
    });
    try {
      const res = await unlockOwnerSession(password);
      markLogout(false);
      set({
        unlocked: true,
        statusLoaded: true,
        initialized: true,
        setupAvailable: false,
        owner: res.owner,
        currentSessionId: res.session_id,
        sessionExpiresAt: res.expires_at,
        idleTimeoutSeconds: res.idle_timeout_seconds,
        csrfToken: res.csrf_token,
        isVerifying: false,
        logoutRevocationPending: false,
        error: null,
        errorCode: null,
        retryAfterSeconds: null,
      });
      broadcastAuthEvent({ type: 'unlocked' });
      return true;
    } catch (err) {
      const info = extractErrorFields(err);
      set({
        unlocked: false,
        isVerifying: false,
        error: info.message,
        errorCode: info.code,
        retryAfterSeconds: info.retryAfterSeconds,
      });
      return false;
    }
  },

  logout: async () => {
    logoutTarget = get().currentSessionId;
    markLogout(true);
    broadcastAuthEvent({ type: 'locked', reason: 'logout' });
    set({ logoutRevocationPending: true });
    const token = get().csrfToken;
    // Always lock local workspace UI and clear runtime focus timer state immediately.
    useFocusStore.getState().reset();
    set({
      unlocked: false,
      owner: null,
      currentSessionId: null,
      sessionExpiresAt: null,
      csrfToken: null,
      error: null,
      errorCode: null,
      retryAfterSeconds: null,
    });

    const attemptLogout = async (csrf: string | null): Promise<void> => {
      try {
        await logoutOwnerSession(csrf);
      } catch (firstErr) {
        if (
          firstErr instanceof AuthApiError &&
          (firstErr.code === 'csrf_invalid' || firstErr.code === 'csrf_missing')
        ) {
          const fresh = await getCsrfToken();
          if (fresh.authenticated && fresh.csrf_token && logoutTarget) {
            await revokeOwnerSession(logoutTarget, fresh.csrf_token);
            return;
          }
          if (!fresh.authenticated) {
            return;
          }
        }
        throw firstErr;
      }
    };

    try {
      await attemptLogout(token);
      markLogout(false);
      set({
        logoutRevocationPending: false,
        error: null,
        errorCode: null,
        retryAfterSeconds: null,
      });
      broadcastAuthEvent({ type: 'locked', reason: 'logout' });
      return true;
    } catch (err) {
      if (isAlreadySignedOutError(err)) {
        markLogout(false);
        set({
          logoutRevocationPending: false,
          error: null,
          errorCode: null,
          retryAfterSeconds: null,
        });
        broadcastAuthEvent({ type: 'locked', reason: 'session_expired' });
        return true;
      }
      const info = extractErrorFields(err);
      set({
        logoutRevocationPending: true,
        error:
          `Workspace locked locally, but server session revocation could not be confirmed (${info.message}). Retry server lockout before leaving this machine.`,
        errorCode: 'logout_revocation_pending',
        retryAfterSeconds: info.retryAfterSeconds,
      });
      broadcastAuthEvent({ type: 'locked', reason: 'logout' });
      return false;
    }
  },

  retryServerLogout: async () => {
    set({ isVerifying: true, retryAfterSeconds: null });
    try {
      const csrf = await getCsrfToken();
      if (!csrf.authenticated) {
        markLogout(false);
        set({
          isVerifying: false,
          unlocked: false,
          logoutRevocationPending: false,
          csrfToken: null,
          error: null,
          errorCode: null,
          retryAfterSeconds: null,
        });
        return true;
      }
      const target = readLogoutTarget();
      if (!target) throw new Error('Previous session identity unavailable. Unlock explicitly and review active sessions.');
      try {
        await revokeOwnerSession(target, csrf.csrf_token);
      } catch (err) {
        if (!(err instanceof AuthApiError && err.code === 'session_not_found')) throw err;
      }
      markLogout(false);
      set({
        isVerifying: false,
        unlocked: false,
        owner: null,
        currentSessionId: null,
        sessionExpiresAt: null,
        csrfToken: null,
        logoutRevocationPending: false,
        error: null,
        errorCode: null,
        retryAfterSeconds: null,
      });
      broadcastAuthEvent({ type: 'locked', reason: 'logout' });
      return true;
    } catch (err) {
      if (isAlreadySignedOutError(err)) {
        markLogout(false);
        set({
          isVerifying: false,
          unlocked: false,
          logoutRevocationPending: false,
          csrfToken: null,
          error: null,
          errorCode: null,
          retryAfterSeconds: null,
        });
        return true;
      }
      const info = extractErrorFields(err);
      set({
        isVerifying: false,
        logoutRevocationPending: true,
        error: `Server session revocation still unconfirmed (${info.message}). Check backend connectivity and retry.`,
        errorCode: 'logout_revocation_pending',
        retryAfterSeconds: info.retryAfterSeconds,
      });
      return false;
    }
  },

  logoutAll: async () => {
    const token = get().csrfToken;
    const res = await logoutAllOwnerSessions(token);
    markLogout(false);
    useFocusStore.getState().reset();
    set({
      unlocked: false,
      owner: null,
      currentSessionId: null,
      sessionExpiresAt: null,
      csrfToken: null,
      logoutRevocationPending: false,
      error: null,
      errorCode: null,
      retryAfterSeconds: null,
    });
    broadcastAuthEvent({ type: 'locked', reason: 'logout_all' });
    return res.revoked_sessions;
  },

  changePassword: async (payload: ChangePasswordPayload) => {
    set({ isVerifying: true, error: null, errorCode: null, retryAfterSeconds: null });
    try {
      await changeOwnerPassword(payload, get().csrfToken);
      markLogout(false);
      useFocusStore.getState().reset();
      set({
        isVerifying: false,
        unlocked: false,
        owner: null,
        currentSessionId: null,
        sessionExpiresAt: null,
        csrfToken: null,
        logoutRevocationPending: false,
        error: null,
        errorCode: null,
        retryAfterSeconds: null,
      });
      broadcastAuthEvent({ type: 'locked', reason: 'password_changed' });
      return true;
    } catch (err) {
      const info = extractErrorFields(err);
      if (info.code === 'session_expired') {
        useFocusStore.getState().reset();
        set({
          isVerifying: false,
          unlocked: false,
          owner: null,
          currentSessionId: null,
          sessionExpiresAt: null,
          csrfToken: null,
          logoutRevocationPending: false,
          error: info.message,
          errorCode: info.code,
          retryAfterSeconds: null,
        });
        broadcastAuthEvent({ type: 'locked', reason: 'session_expired', message: info.message });
      } else {
        set({
          isVerifying: false,
          error: info.message,
          errorCode: info.code,
          retryAfterSeconds: info.retryAfterSeconds,
        });
      }
      return false;
    }
  },

  setCsrfToken: (token) => set({ csrfToken: token }),

  handleSessionExpired: (message) => {
    const msg = message ?? 'Your authentication session expired. Unlock SiriusOS again.';
    markLogout(false);
    useFocusStore.getState().reset();
    set({
      unlocked: false,
      owner: null,
      currentSessionId: null,
      sessionExpiresAt: null,
      csrfToken: null,
      logoutRevocationPending: false,
      error: msg,
      errorCode: 'session_expired',
      retryAfterSeconds: null,
    });
    broadcastAuthEvent({ type: 'locked', reason: 'session_expired', message: msg });
  },

  applyExternalLock: (reason, message) => {
    useFocusStore.getState().reset();
    const keepPendingWarning =
      reason !== 'session_expired' &&
      get().logoutRevocationPending &&
      get().errorCode === 'logout_revocation_pending';
    set({
      unlocked: false,
      owner: null,
      currentSessionId: null,
      sessionExpiresAt: null,
      csrfToken: null,
      ...(keepPendingWarning
        ? {}
        : {
            error:
              reason === 'session_expired' ? (message ?? 'Session locked in another tab.') : null,
            errorCode: reason === 'session_expired' ? 'session_expired' : null,
            retryAfterSeconds: null,
          }),
    });
  },

  clearError: () => set({ error: null, errorCode: null, retryAfterSeconds: null }),
}));
