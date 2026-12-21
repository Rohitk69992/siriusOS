export interface PasswordPolicyDto {
  min_length: number;
  max_length: number;
}

export interface OwnerIdentityDto {
  id: string;
  username: string;
  display_name: string;
  password_updated_at: string | null;
}

export interface AuthStatusDto {
  initialized: boolean;
  setup_available: boolean;
  authenticated: boolean;
  password_policy: PasswordPolicyDto;
  owner: OwnerIdentityDto | null;
  current_session_id: string | null;
  session_expires_at: string | null;
  session_last_seen_at: string | null;
  idle_timeout_seconds: number | null;
}

export interface CsrfTokenDto {
  csrf_token: string;
  authenticated: boolean;
}

export interface SetupOwnerPayload {
  bootstrap_token: string;
  display_name: string;
  password: string;
  confirm_password: string;
}

export interface SetupOwnerDto {
  initialized: boolean;
  setup_available: boolean;
  redirect_to_login: boolean;
}

export interface UnlockResponseDto {
  authenticated: boolean;
  owner: OwnerIdentityDto;
  session_id: string;
  expires_at: string;
  idle_timeout_seconds: number;
  csrf_token: string;
}

export interface LogoutResponseDto {
  authenticated: boolean;
  revoked_sessions: number;
}

export interface ChangePasswordPayload {
  current_password: string;
  new_password: string;
  confirm_password: string;
}

export interface ChangePasswordDto {
  password_changed: boolean;
  revoked_sessions: number;
  reauthentication_required: boolean;
}

export interface SessionSummaryDto {
  id: string;
  created_at: string;
  last_seen_at: string;
  expires_at: string;
  device_summary: string;
  ip_address: string | null;
  is_current: boolean;
}

export interface SessionListDto {
  sessions: SessionSummaryDto[];
  max_active_sessions: number;
}

export interface SecurityEventDto {
  id: string;
  event_type: string;
  outcome: string;
  client_ip: string | null;
  request_id: string | null;
  details: Record<string, unknown>;
  occurred_at: string;
}

export interface SecurityEventsDto {
  events: SecurityEventDto[];
  total_returned: number;
  limit: number;
  offset: number;
}

export class AuthApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly retryAfterSeconds: number | null;

  constructor(options: {
    message: string;
    status: number;
    code: string;
    retryAfterSeconds?: number | null;
  }) {
    super(options.message);
    this.name = 'AuthApiError';
    this.status = options.status;
    this.code = options.code;
    this.retryAfterSeconds = options.retryAfterSeconds ?? null;
  }
}

async function parseJsonSafe(response: Response): Promise<Record<string, unknown> | null> {
  const contentType = response.headers.get('content-type') ?? '';
  if (!contentType.toLowerCase().includes('application/json')) {
    return null;
  }
  try {
    const data = await response.json();
    return data && typeof data === 'object' ? (data as Record<string, unknown>) : null;
  } catch {
    return null;
  }
}

function normalizeHttpError(response: Response, payload: Record<string, unknown> | null): AuthApiError {
  const retryHeader = response.headers.get('retry-after');
  const parsedRetry = retryHeader ? Number.parseInt(retryHeader, 10) : Number.NaN;
  const retryAfterSeconds = Number.isFinite(parsedRetry) && parsedRetry > 0 ? parsedRetry : null;

  const backendCode = typeof payload?.code === 'string' ? payload.code : '';
  const backendDetail = typeof payload?.detail === 'string' ? payload.detail : '';

  if (response.status === 502 || response.status === 504 || (!payload && response.status >= 500)) {
    return new AuthApiError({
      status: response.status,
      code: 'backend_unavailable',
      message:
        'SiriusOS backend service is unavailable. Ensure the FastAPI server is running on 127.0.0.1:8000.',
    });
  }

  if (response.status === 503 && (!backendCode || backendCode === 'http_error')) {
    return new AuthApiError({
      status: response.status,
      code: 'database_unavailable',
      message: backendDetail || 'PostgreSQL authentication database is unavailable.',
    });
  }

  if (response.status === 429) {
    return new AuthApiError({
      status: 429,
      code: backendCode || 'rate_limit_exceeded',
      retryAfterSeconds: retryAfterSeconds ?? 30,
      message:
        backendDetail ||
        `Too many attempts. Wait ${retryAfterSeconds ?? 30} seconds before retrying.`,
    });
  }

  let mappedCode = backendCode || `http_${response.status}`;
  if (response.status === 401 && backendCode === 'session_invalid') {
    mappedCode = 'session_expired';
  }

  return new AuthApiError({
    status: response.status,
    code: mappedCode,
    retryAfterSeconds,
    message: backendDetail || `Authentication request failed (${response.status}).`,
  });
}

async function requestJson<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      ...init,
      credentials: 'same-origin',
      headers: {
        ...(init.body ? { 'Content-Type': 'application/json' } : {}),
        ...(init.headers ?? {}),
      },
    });
  } catch {
    throw new AuthApiError({
      status: 0,
      code: 'backend_unavailable',
      message:
        'Unable to reach the SiriusOS authentication backend. Verify the local API server is running.',
    });
  }

  const payload = await parseJsonSafe(response);
  if (!response.ok) {
    throw normalizeHttpError(response, payload);
  }

  if (payload === null) {
    throw new AuthApiError({
      status: response.status,
      code: 'backend_unavailable',
      message: 'Received an unexpected non-JSON response from the authentication server.',
    });
  }

  return payload as unknown as T;
}

export async function getAuthStatus(): Promise<AuthStatusDto> {
  return requestJson<AuthStatusDto>('/api/v1/auth/status', {
    method: 'GET',
    cache: 'no-store',
  });
}

export async function getCsrfToken(): Promise<CsrfTokenDto> {
  return requestJson<CsrfTokenDto>('/api/v1/auth/csrf', {
    method: 'GET',
    cache: 'no-store',
  });
}

export async function setupOwnerAccount(payload: SetupOwnerPayload): Promise<SetupOwnerDto> {
  const csrf = await getCsrfToken();
  return requestJson<SetupOwnerDto>('/api/v1/auth/setup', {
    method: 'POST',
    headers: {
      'X-CSRF-Token': csrf.csrf_token,
    },
    body: JSON.stringify(payload),
  });
}

export async function unlockOwnerSession(password: string): Promise<UnlockResponseDto> {
  const csrf = await getCsrfToken();
  return requestJson<UnlockResponseDto>('/api/v1/auth/unlock', {
    method: 'POST',
    headers: {
      'X-CSRF-Token': csrf.csrf_token,
    },
    body: JSON.stringify({ password }),
  });
}

async function resolveSessionCsrfToken(currentCsrfToken: string | null): Promise<string> {
  if (currentCsrfToken) {
    return currentCsrfToken;
  }
  const res = await getCsrfToken();
  if (!res.authenticated) {
    throw new AuthApiError({
      status: 401,
      code: 'session_expired',
      message: 'Authentication session expired. Please unlock the workspace again.',
    });
  }
  return res.csrf_token;
}

export async function logoutOwnerSession(csrfToken: string | null): Promise<LogoutResponseDto> {
  const token = await resolveSessionCsrfToken(csrfToken);
  return requestJson<LogoutResponseDto>('/api/v1/auth/logout', {
    method: 'POST',
    headers: {
      'X-CSRF-Token': token,
    },
    body: JSON.stringify({}),
  });
}

export async function logoutAllOwnerSessions(csrfToken: string | null): Promise<LogoutResponseDto> {
  const token = await resolveSessionCsrfToken(csrfToken);
  return requestJson<LogoutResponseDto>('/api/v1/auth/logout-all', {
    method: 'POST',
    headers: {
      'X-CSRF-Token': token,
    },
    body: JSON.stringify({}),
  });
}

export async function changeOwnerPassword(
  payload: ChangePasswordPayload,
  csrfToken: string | null,
): Promise<ChangePasswordDto> {
  const token = await resolveSessionCsrfToken(csrfToken);
  return requestJson<ChangePasswordDto>('/api/v1/auth/password', {
    method: 'POST',
    headers: {
      'X-CSRF-Token': token,
    },
    body: JSON.stringify(payload),
  });
}

export async function listOwnerSessions(): Promise<SessionListDto> {
  return requestJson<SessionListDto>('/api/v1/auth/sessions', {
    method: 'GET',
    cache: 'no-store',
  });
}

export async function revokeOwnerSession(
  sessionId: string,
  csrfToken: string | null,
): Promise<LogoutResponseDto> {
  const token = await resolveSessionCsrfToken(csrfToken);
  return requestJson<LogoutResponseDto>(`/api/v1/auth/sessions/${encodeURIComponent(sessionId)}`, {
    method: 'DELETE',
    headers: {
      'X-CSRF-Token': token,
    },
  });
}

export async function listSecurityEvents(limit = 30, offset = 0): Promise<SecurityEventsDto> {
  return requestJson<SecurityEventsDto>(
    `/api/v1/auth/security-events?limit=${limit}&offset=${offset}`,
    {
      method: 'GET',
      cache: 'no-store',
    },
  );
}
