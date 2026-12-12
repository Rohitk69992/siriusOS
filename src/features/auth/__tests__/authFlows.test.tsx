import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { Providers } from '@/app/Providers';
import { LoginPage } from '@/features/auth/LoginPage';
import { SettingsPage } from '@/features/settings/SettingsPage';
import { workspaceService } from '@/services/mock/mockWorkspaceService';
import { resetDbConnectionForTests } from '@/storage/db';
import { useAuthStore, broadcastAuthEvent } from '@/stores/useAuthStore';
import { useFocusStore } from '@/stores/useFocusStore';
import { AppRoutes } from '@/app/Router';

function jsonResponse(body: unknown, status = 200, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json', ...headers },
  });
}

function resetStore() {
  useFocusStore.getState().reset();
  useAuthStore.setState({
    unlocked: false,
    statusLoaded: false,
    isInitializing: false,
    initialized: false,
    setupAvailable: false,
    passwordPolicy: { minLength: 15, maxLength: 128 },
    owner: null,
    currentSessionId: null,
    sessionExpiresAt: null,
    idleTimeoutSeconds: null,
    csrfToken: null,
    isVerifying: false,
    logoutRevocationPending: false,
    error: null,
    errorCode: null,
    retryAfterSeconds: null,
  });
}

describe('Phase 2.2.1 Authentication & First-Time Setup UI Flows', () => {
  beforeEach(async () => {
    resetDbConnectionForTests();
    resetStore();
    await workspaceService.resetWorkspace();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('renders first-time setup with optional display name, visibility toggles, validates policy, and transitions cleanly to login without persisting secrets', async () => {
    let setupPayloadReceived: Record<string, unknown> | null = null;
    const chosenPassphrase = 'aurora   nebula cosmos 2026! ✨';

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url === '/api/v1/auth/csrf') {
        return jsonResponse({ csrf_token: 'preauth-setup-csrf', authenticated: false });
      }
      if (url === '/api/v1/auth/setup') {
        const headers = new Headers(init?.headers);
        expect(headers.get('x-csrf-token')).toBe('preauth-setup-csrf');
        setupPayloadReceived = JSON.parse(String(init?.body ?? '{}')) as Record<string, unknown>;
        return jsonResponse({
          initialized: true,
          setup_available: false,
          redirect_to_login: true,
        });
      }
      throw new Error(`Unexpected URL: ${url}`);
    });

    useAuthStore.setState({
      statusLoaded: true,
      initialized: false,
      setupAvailable: true,
      unlocked: false,
      passwordPolicy: { minLength: 15, maxLength: 128 },
    });

    const user = userEvent.setup();
    render(
      <Providers>
        <MemoryRouter initialEntries={['/login']}>
          <LoginPage />
        </MemoryRouter>
      </Providers>,
    );

    expect(screen.getByText('First-Time Owner Setup')).toBeInTheDocument();
    expect(screen.queryByLabelText(/email|phone|username/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/sirius-demo/i)).not.toBeInTheDocument();

    const tokenInput = screen.getByLabelText('Bootstrap Authorization Token');
    const passwordInput = screen.getByLabelText('Create Password') as HTMLInputElement;
    const confirmInput = screen.getByLabelText('Confirm Password') as HTMLInputElement;

    // Visibility toggle works cleanly
    expect(passwordInput.type).toBe('password');
    await user.click(screen.getByRole('button', { name: 'Show password' }));
    expect(passwordInput.type).toBe('text');

    await user.type(tokenInput, 'cli-bootstrap-token-sample-1234567890');
    await user.type(passwordInput, chosenPassphrase);
    await user.type(confirmInput, 'different-confirmation-1234567890');
    await user.click(screen.getByRole('button', { name: /initialize workspace/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent(/do not match/i);
    expect(setupPayloadReceived).toBeNull();

    await user.clear(confirmInput);
    await user.type(confirmInput, chosenPassphrase);
    await user.click(screen.getByRole('button', { name: /initialize workspace/i }));

    await waitFor(() => {
      expect(screen.getByText('Owner Access')).toBeInTheDocument();
    });
    expect(screen.getByRole('status')).toHaveTextContent(/workspace initialized/i);
    expect(setupPayloadReceived).toEqual({
      bootstrap_token: 'cli-bootstrap-token-sample-1234567890',
      display_name: '',
      password: chosenPassphrase,
      confirm_password: chosenPassphrase,
    });

    // Zero secrets, passwords, CSRF tokens, or auth flags persisted in browser storage
    const serializedLocal = JSON.stringify({ ...window.localStorage });
    expect(serializedLocal).not.toContain('cli-bootstrap-token-sample-1234567890');
    expect(serializedLocal).not.toContain(chosenPassphrase);
    expect(serializedLocal).not.toContain('preauth-setup-csrf');
    expect(serializedLocal).not.toContain('prototype_unlocked');
    expect(window.sessionStorage.length).toBe(0);
  });

  it('fails closed when authentication backend is unreachable and never unlocks without API', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValue(new TypeError('Failed to fetch'));

    await useAuthStore.getState().initializeAuth(true);

    render(
      <Providers>
        <MemoryRouter initialEntries={['/login']}>
          <LoginPage />
        </MemoryRouter>
      </Providers>,
    );

    expect(screen.getByText('Authentication Service Unavailable')).toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent(/unable to reach/i);
    expect(screen.queryByRole('button', { name: /unlock workspace/i })).not.toBeInTheDocument();
  });

  it('shows restricted notice when workspace is uninitialized and setup is disabled remotely', () => {
    useAuthStore.setState({
      statusLoaded: true,
      initialized: false,
      setupAvailable: false,
      unlocked: false,
      errorCode: null,
      error: null,
    });

    render(
      <Providers>
        <MemoryRouter initialEntries={['/login']}>
          <LoginPage />
        </MemoryRouter>
      </Providers>,
    );

    expect(screen.getByText('Workspace Not Initialized')).toBeInTheDocument();
    expect(screen.queryByLabelText('Bootstrap Authorization Token')).not.toBeInTheDocument();
  });

  it('wires Settings Security tab to real sessions, security events, and password rotation', async () => {
    let passwordChanged = false;
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url === '/api/v1/auth/sessions') {
        return jsonResponse({
          sessions: [
            {
              id: 'sess-1',
              created_at: '2026-12-06T12:00:00Z',
              last_seen_at: '2026-12-06T12:05:00Z',
              expires_at: '2026-12-13T12:00:00Z',
              device_summary: 'Edge on Windows',
              ip_address: '127.0.0.1',
              is_current: true,
            },
          ],
          max_active_sessions: 10,
        });
      }
      if (url.startsWith('/api/v1/auth/security-events')) {
        return jsonResponse({
          events: [
            {
              id: 'ev-1',
              event_type: 'login_success',
              outcome: 'success',
              client_ip: '127.0.0.1',
              request_id: 'req-1',
              details: {},
              occurred_at: '2026-12-06T12:00:00Z',
            },
          ],
          total_returned: 1,
          limit: 25,
          offset: 0,
        });
      }
      if (url === '/api/v1/auth/password') {
        const headers = new Headers(init?.headers);
        expect(headers.get('x-csrf-token')).toBe('active-session-csrf');
        passwordChanged = true;
        return jsonResponse({
          password_changed: true,
          revoked_sessions: 1,
          reauthentication_required: true,
        });
      }
      throw new Error(`Unexpected URL: ${url}`);
    });

    useAuthStore.setState({
      unlocked: true,
      statusLoaded: true,
      initialized: true,
      setupAvailable: false,
      passwordPolicy: { minLength: 15, maxLength: 128 },
      owner: {
        id: 'owner-1',
        username: 'owner',
        display_name: 'Explorer',
        password_updated_at: '2026-12-06T12:00:00Z',
      },
      currentSessionId: 'sess-1',
      csrfToken: 'active-session-csrf',
    });

    const user = userEvent.setup();
    render(
      <Providers>
        <MemoryRouter initialEntries={['/settings']}>
          <Routes>
            <Route path="/settings" element={<SettingsPage defaultTab="security" />} />
            <Route path="/login" element={<div>Redirected To Login</div>} />
          </Routes>
        </MemoryRouter>
      </Providers>,
    );

    expect(
      await screen.findByText(/PostgreSQL \+ Argon2id Single-Owner Authentication Active/i),
    ).toBeInTheDocument();
    expect(await screen.findByText('Edge on Windows')).toBeInTheDocument();
    expect(await screen.findByText('login_success')).toBeInTheDocument();

    await user.type(screen.getByLabelText('Current Password'), 'old-passphrase-123456!');
    await user.type(screen.getByLabelText('New Password'), 'new-vermilion-orbit-2026!');
    await user.type(screen.getByLabelText('Confirm New Password'), 'new-vermilion-orbit-2026!');
    await user.click(screen.getByRole('button', { name: /update password/i }));

    expect(await screen.findByText('Redirected To Login')).toBeInTheDocument();
    expect(passwordChanged).toBe(true);
    expect(useAuthStore.getState().unlocked).toBe(false);
    expect(useAuthStore.getState().csrfToken).toBeNull();
  });

  it('locks locally on failed server logout, clears runtime timer, blocks silent re-unlock, and confirms retry', async () => {
    let serverSessionStillAlive = true;
    let logoutAttempts = 0;

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url === '/api/v1/auth/logout' || url === '/api/v1/auth/sessions/sess-live') {
        logoutAttempts += 1;
        if (logoutAttempts === 1) {
          return jsonResponse(
            {
              detail: 'Temporary upstream timeout',
              code: 'service_unavailable',
              status: 503,
            },
            503,
          );
        }
        serverSessionStillAlive = false;
        return jsonResponse({ authenticated: false, revoked_sessions: 1 });
      }
      if (url === '/api/v1/auth/csrf') {
        return jsonResponse({ csrf_token: 'retry-csrf', authenticated: serverSessionStillAlive });
      }
      if (url === '/api/v1/auth/status') {
        return jsonResponse({
          initialized: true,
          setup_available: false,
          authenticated: serverSessionStillAlive,
          password_policy: { min_length: 15, max_length: 128 },
          owner: null,
          current_session_id: null,
          session_expires_at: null,
          session_last_seen_at: null,
          idle_timeout_seconds: 3600,
        });
      }
      throw new Error(`Unexpected URL: ${url}`);
    });

    useFocusStore.getState().start();
    expect(useFocusStore.getState().active).toBe(true);

    useAuthStore.setState({
      unlocked: true,
      statusLoaded: true,
      initialized: true,
      setupAvailable: false,
      owner: {
        id: 'owner-1',
        username: 'owner',
        display_name: 'Explorer',
        password_updated_at: null,
      },
      currentSessionId: 'sess-live',
      csrfToken: 'live-csrf',
    });

    const ok = await useAuthStore.getState().logout();
    expect(ok).toBe(false);
    expect(useAuthStore.getState().unlocked).toBe(false);
    expect(useAuthStore.getState().logoutRevocationPending).toBe(true);
    expect(useAuthStore.getState().errorCode).toBe('logout_revocation_pending');
    expect(useFocusStore.getState().active).toBe(false);

    // Simulate a reload losing in-memory state while the server still accepts the cookie.
    expect(localStorage.getItem('siriusos.logoutPending')).toBe('1');
    useAuthStore.setState({ logoutRevocationPending: false });
    await useAuthStore.getState().initializeAuth(true);
    expect(useAuthStore.getState().unlocked).toBe(false);
    expect(useAuthStore.getState().logoutRevocationPending).toBe(true);

    const user = userEvent.setup();
    render(
      <Providers>
        <MemoryRouter initialEntries={['/login']}>
          <LoginPage />
        </MemoryRouter>
      </Providers>,
    );

    const retryBtn = await screen.findByRole('button', { name: /Confirm Server Lockout/i });
    await user.click(retryBtn);

    await waitFor(() => {
      expect(useAuthStore.getState().logoutRevocationPending).toBe(false);
    });
    expect(useAuthStore.getState().errorCode).toBeNull();
    expect(logoutAttempts).toBe(2);
    expect(localStorage.getItem('siriusos.logoutPending')).toBeNull();
  });

  it('coordinates cross-tab lock events without transmitting secrets via BroadcastChannel', async () => {
    const sentMessages: unknown[] = [];
    const listeners = new Set<(ev: MessageEvent) => void>();

    class MockBroadcastChannel {
      name: string;
      constructor(name: string) {
        this.name = name;
      }
      postMessage(data: unknown) {
        sentMessages.push(data);
        for (const fn of listeners) {
          fn(new MessageEvent('message', { data }));
        }
      }
      addEventListener(_type: string, fn: (ev: MessageEvent) => void) {
        listeners.add(fn);
      }
      removeEventListener(_type: string, fn: (ev: MessageEvent) => void) {
        listeners.delete(fn);
      }
      close() {}
    }

    vi.stubGlobal('BroadcastChannel', MockBroadcastChannel);

    useAuthStore.setState({
      unlocked: true,
      statusLoaded: true,
      initialized: true,
      setupAvailable: false,
      csrfToken: 'super-secret-csrf-never-broadcast',
      sessionExpiresAt: new Date(Date.now() + 60_000).toISOString(),
    });
    useFocusStore.getState().start();

    render(
      <Providers>
        <MemoryRouter initialEntries={['/login']}>
          <AppRoutes />
        </MemoryRouter>
      </Providers>,
    );

    broadcastAuthEvent({ type: 'locked', reason: 'session_expired', message: 'Locked elsewhere' });

    await waitFor(() => {
      expect(useAuthStore.getState().unlocked).toBe(false);
    });
    expect(useAuthStore.getState().errorCode).toBe('session_expired');
    expect(useFocusStore.getState().active).toBe(false);
    expect(JSON.stringify(sentMessages)).not.toContain('super-secret-csrf-never-broadcast');
  });
});
