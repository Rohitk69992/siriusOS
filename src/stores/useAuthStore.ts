import { create } from 'zustand';
import {
  AuthApiError,
  changeOwnerPassword,
  getAuthStatus,
  getCsrfToken,
  logoutAllOwnerSessions,
  logoutOwnerSession,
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
  error: string | null;
  errorCode: string | null;
  retryAfterSeconds: number | null;
  initializeAuth: (force?: boolean) => Promise<void>;
  completeSetup: (payload: SetupOwnerPayload) => Promise<boolean>;
  unlock: (password: string) => Promise<boolean>;
  logout: () => Promise<void>;
  logoutAll: () => Promise<number>;
  changePassword: (payload: ChangePasswordPayload) => Promise<boolean>;
  setCsrfToken: (token: string | null) => void;
  handleSessionExpired: (message?: string) => void;
  clearError: () => void;
}

let inFlightInitPromise: Promise<void> | null = null;

function extractErrorFields(err: unknown): {
  message: string;
  code: string;
  retryAfterSeconds: number | null;
} {
  if (err instanceof AuthApiError) {
    return {
      message: err.message,
      code: err.code,
      retryAfterSeconds: err.retryAfterSeconds,
    };
  }
  return {
    message: err instanceof Error ? err.message : 'Authentication request failed.',
    code: 'unexpected_auth_error',
    retryAfterSeconds: null,
  };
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

        const currentErrorCode = get().errorCode;
        const shouldClearAvailabilityError =
          currentErrorCode === 'backend_unavailable' || currentErrorCode === 'database_unavailable';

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
      set({
        isVerifying: false,
        initialized: res.initialized,
        setupAvailable: res.setup_available,
        unlocked: false,
        csrfToken: null,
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
    set({ isVerifying: true, error: null, errorCode: null, retryAfterSeconds: null });
    try {
      const res = await unlockOwnerSession(password);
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
        error: null,
        errorCode: null,
        retryAfterSeconds: null,
      });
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
    const token = get().csrfToken;
    try {
      await logoutOwnerSession(token);
    } catch {
      // Clear local authenticated UI state even if session already expired on server.
    } finally {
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
    }
  },

  logoutAll: async () => {
    const token = get().csrfToken;
    const res = await logoutAllOwnerSessions(token);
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
    return res.revoked_sessions;
  },

  changePassword: async (payload: ChangePasswordPayload) => {
    set({ isVerifying: true, error: null, errorCode: null, retryAfterSeconds: null });
    try {
      await changeOwnerPassword(payload, get().csrfToken);
      set({
        isVerifying: false,
        unlocked: false,
        owner: null,
        currentSessionId: null,
        sessionExpiresAt: null,
        csrfToken: null,
        error: null,
        errorCode: null,
        retryAfterSeconds: null,
      });
      return true;
    } catch (err) {
      const info = extractErrorFields(err);
      if (info.code === 'session_expired') {
        set({
          isVerifying: false,
          unlocked: false,
          owner: null,
          currentSessionId: null,
          sessionExpiresAt: null,
          csrfToken: null,
          error: info.message,
          errorCode: info.code,
          retryAfterSeconds: null,
        });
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

  handleSessionExpired: (message) =>
    set({
      unlocked: false,
      owner: null,
      currentSessionId: null,
      sessionExpiresAt: null,
      csrfToken: null,
      error: message ?? 'Your authentication session expired. Unlock SiriusOS again.',
      errorCode: 'session_expired',
      retryAfterSeconds: null,
    }),

  clearError: () => set({ error: null, errorCode: null, retryAfterSeconds: null }),
}));
