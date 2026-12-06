import { useCallback, useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Activity,
  Eye,
  EyeOff,
  KeyRound,
  Laptop,
  LogOut,
  RefreshCw,
  ShieldCheck,
  Trash2,
} from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import {
  AuthApiError,
  listOwnerSessions,
  listSecurityEvents,
  revokeOwnerSession,
  type SecurityEventDto,
  type SessionSummaryDto,
} from '@/services/auth/authApi';
import { assessPasswordStrength } from '@/services/auth/passwordPolicy';
import { useAuthStore } from '@/stores/useAuthStore';

function formatTimestamp(iso: string | null | undefined): string {
  if (!iso) return '—';
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return iso;
  return dt.toLocaleString();
}

function outcomeVariant(outcome: string): 'success' | 'error' | 'warning' | 'neutral' {
  if (outcome === 'success') return 'success';
  if (outcome === 'failure' || outcome === 'denied') return 'error';
  if (outcome === 'warning') return 'warning';
  return 'neutral';
}

export function SecuritySettingsSection() {
  const navigate = useNavigate();

  const owner = useAuthStore((s) => s.owner);
  const passwordPolicy = useAuthStore((s) => s.passwordPolicy);
  const csrfToken = useAuthStore((s) => s.csrfToken);
  const isVerifying = useAuthStore((s) => s.isVerifying);
  const authError = useAuthStore((s) => s.error);
  const changePassword = useAuthStore((s) => s.changePassword);
  const logoutAll = useAuthStore((s) => s.logoutAll);
  const handleSessionExpired = useAuthStore((s) => s.handleSessionExpired);
  const clearError = useAuthStore((s) => s.clearError);

  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmNewPassword, setConfirmNewPassword] = useState('');
  const [showCurrent, setShowCurrent] = useState(false);
  const [showNew, setShowNew] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const [passwordFormError, setPasswordFormError] = useState<string | null>(null);

  const [sessions, setSessions] = useState<SessionSummaryDto[]>([]);
  const [maxSessions, setMaxSessions] = useState<number>(10);
  const [events, setEvents] = useState<SecurityEventDto[]>([]);
  const [telemetryLoading, setTelemetryLoading] = useState<boolean>(false);
  const [telemetryError, setTelemetryError] = useState<string | null>(null);
  const [revokingId, setRevokingId] = useState<string | null>(null);
  const [revokingAll, setRevokingAll] = useState<boolean>(false);

  const newStrength = useMemo(
    () => assessPasswordStrength(newPassword, passwordPolicy),
    [newPassword, passwordPolicy],
  );

  const loadSecurityTelemetry = useCallback(async () => {
    setTelemetryLoading(true);
    setTelemetryError(null);
    try {
      const [sessRes, evRes] = await Promise.all([
        listOwnerSessions(),
        listSecurityEvents(25, 0),
      ]);
      setSessions(sessRes.sessions);
      setMaxSessions(sessRes.max_active_sessions);
      setEvents(evRes.events);
    } catch (err) {
      if (err instanceof AuthApiError && (err.status === 401 || err.code === 'session_expired')) {
        handleSessionExpired(err.message);
        navigate('/login', { replace: true });
        return;
      }
      setTelemetryError(
        err instanceof Error ? err.message : 'Unable to load active sessions and audit events.',
      );
    } finally {
      setTelemetryLoading(false);
    }
  }, [handleSessionExpired, navigate]);

  useEffect(() => {
    void loadSecurityTelemetry();
  }, [loadSecurityTelemetry]);

  const handlePasswordSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setPasswordFormError(null);
    clearError();

    if (!currentPassword) {
      setPasswordFormError('Enter your current workspace password.');
      return;
    }
    if (!newStrength.isValidForSubmission) {
      setPasswordFormError(
        newStrength.guidance[0] ?? `New password must be at least ${passwordPolicy.minLength} characters.`,
      );
      return;
    }
    if (newPassword !== confirmNewPassword) {
      setPasswordFormError('New password and confirmation do not match.');
      return;
    }

    const ok = await changePassword({
      current_password: currentPassword,
      new_password: newPassword,
      confirm_password: confirmNewPassword,
    });

    if (ok) {
      setCurrentPassword('');
      setNewPassword('');
      setConfirmNewPassword('');
      navigate('/login', { replace: true });
    } else if (!useAuthStore.getState().unlocked) {
      navigate('/login', { replace: true });
    }
  };

  const handleRevokeSession = async (sess: SessionSummaryDto) => {
    setRevokingId(sess.id);
    setTelemetryError(null);
    try {
      await revokeOwnerSession(sess.id, csrfToken);
      if (sess.is_current) {
        handleSessionExpired('Current session was revoked. Sign in again to unlock.');
        navigate('/login', { replace: true });
        return;
      }
      await loadSecurityTelemetry();
    } catch (err) {
      if (err instanceof AuthApiError && (err.status === 401 || err.code === 'session_expired')) {
        handleSessionExpired(err.message);
        navigate('/login', { replace: true });
        return;
      }
      setTelemetryError(err instanceof Error ? err.message : 'Unable to revoke session.');
    } finally {
      setRevokingId(null);
    }
  };

  const handleRevokeAll = async () => {
    setRevokingAll(true);
    setTelemetryError(null);
    try {
      await logoutAll();
      navigate('/login', { replace: true });
    } catch (err) {
      if (err instanceof AuthApiError && (err.status === 401 || err.code === 'session_expired')) {
        handleSessionExpired(err.message);
        navigate('/login', { replace: true });
        return;
      }
      setTelemetryError(err instanceof Error ? err.message : 'Unable to revoke all sessions.');
    } finally {
      setRevokingAll(false);
    }
  };

  const visiblePasswordError = passwordFormError ?? authError;

  return (
    <div className="space-y-6">
      {/* Live Security Status Banner */}
      <div className="rounded-[8px] border border-[var(--status-success)]/30 bg-[var(--status-success-soft)] p-3.5 text-xs space-y-1.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-1.5 font-medium text-[var(--status-success)]">
            <ShieldCheck className="w-4 h-4 shrink-0" />
            <span>PostgreSQL + Argon2id Single-Owner Authentication Active</span>
          </div>
          <Badge variant="success">Verified Session</Badge>
        </div>
        <p className="text-[var(--text-secondary)] leading-relaxed">
          {owner?.display_name ? `Owner label: ${owner.display_name} · ` : ''}
          Password updated: {formatTimestamp(owner?.password_updated_at)}. Workspace items
          currently remain stored locally in browser IndexedDB until Phase 2.3 API integration.
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-8">
        {/* Password Change Form */}
        <section className="space-y-3.5 rounded-[8px] border border-[var(--border-primary)] bg-[var(--bg-surface)] p-4">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-sm font-medium flex items-center gap-1.5">
              <KeyRound className="w-4 h-4 text-[var(--accent-primary)]" />
              Change Owner Password
            </h2>
            <Badge variant="accent">Argon2id</Badge>
          </div>
          <p className="text-xs text-[var(--text-secondary)]">
            Changing your password increments credential version, revokes all active sessions, and
            requires fresh authentication.
          </p>

          <form onSubmit={handlePasswordSubmit} className="space-y-3">
            {/* Current Password */}
            <div className="space-y-1">
              <label
                htmlFor="settings-current-password"
                className="text-xs font-medium text-[var(--text-secondary)]"
              >
                Current Password
              </label>
              <div className="relative">
                <input
                  id="settings-current-password"
                  type={showCurrent ? 'text' : 'password'}
                  autoComplete="current-password"
                  value={currentPassword}
                  onChange={(e) => {
                    setCurrentPassword(e.target.value);
                    setPasswordFormError(null);
                    clearError();
                  }}
                  placeholder="Enter current password"
                  className="h-8.5 w-full rounded-[6px] border border-[var(--border-primary)] bg-[var(--bg-app)] pl-2.5 pr-9 text-[13.5px] text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:border-[var(--accent-primary)] focus:outline-none"
                />
                <button
                  type="button"
                  aria-label={showCurrent ? 'Hide current password' : 'Show current password'}
                  onClick={() => setShowCurrent((v) => !v)}
                  className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-1 text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
                >
                  {showCurrent ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
                </button>
              </div>
            </div>

            {/* New Password */}
            <div className="space-y-1">
              <label
                htmlFor="settings-new-password"
                className="text-xs font-medium text-[var(--text-secondary)]"
              >
                New Password
              </label>
              <div className="relative">
                <input
                  id="settings-new-password"
                  type={showNew ? 'text' : 'password'}
                  autoComplete="new-password"
                  maxLength={passwordPolicy.maxLength}
                  value={newPassword}
                  onChange={(e) => {
                    setNewPassword(e.target.value);
                    setPasswordFormError(null);
                    clearError();
                  }}
                  placeholder={`At least ${passwordPolicy.minLength} characters`}
                  className="h-8.5 w-full rounded-[6px] border border-[var(--border-primary)] bg-[var(--bg-app)] pl-2.5 pr-9 text-[13.5px] text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:border-[var(--accent-primary)] focus:outline-none"
                />
                <button
                  type="button"
                  aria-label={showNew ? 'Hide new password' : 'Show new password'}
                  onClick={() => setShowNew((v) => !v)}
                  className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-1 text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
                >
                  {showNew ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
                </button>
              </div>
              <div className="flex items-center justify-between text-[11px] text-[var(--text-muted)] pt-0.5">
                <span>Strength: {newStrength.label}</span>
                <span className="font-mono">
                  {newStrength.length}/{passwordPolicy.minLength}+ chars
                </span>
              </div>
            </div>

            {/* Confirm New Password */}
            <div className="space-y-1">
              <label
                htmlFor="settings-confirm-new-password"
                className="text-xs font-medium text-[var(--text-secondary)]"
              >
                Confirm New Password
              </label>
              <div className="relative">
                <input
                  id="settings-confirm-new-password"
                  type={showConfirm ? 'text' : 'password'}
                  autoComplete="new-password"
                  maxLength={passwordPolicy.maxLength}
                  value={confirmNewPassword}
                  onChange={(e) => {
                    setConfirmNewPassword(e.target.value);
                    setPasswordFormError(null);
                    clearError();
                  }}
                  placeholder="Re-enter new password"
                  className="h-8.5 w-full rounded-[6px] border border-[var(--border-primary)] bg-[var(--bg-app)] pl-2.5 pr-9 text-[13.5px] text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:border-[var(--accent-primary)] focus:outline-none"
                />
                <button
                  type="button"
                  aria-label={showConfirm ? 'Hide confirmation password' : 'Show confirmation password'}
                  onClick={() => setShowConfirm((v) => !v)}
                  className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-1 text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
                >
                  {showConfirm ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
                </button>
              </div>
            </div>

            {visiblePasswordError && (
              <p role="alert" className="text-xs text-[var(--status-error)]">
                {visiblePasswordError}
              </p>
            )}

            <Button type="submit" size="sm" variant="primary" loading={isVerifying}>
              Update Password
            </Button>
          </form>
        </section>

        {/* Active Sessions & Devices */}
        <section className="space-y-3.5 rounded-[8px] border border-[var(--border-primary)] bg-[var(--bg-surface)] p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-medium flex items-center gap-1.5">
              <Laptop className="w-4 h-4 text-[var(--accent-primary)]" />
              Active Sessions &amp; Devices
            </h2>
            <div className="flex items-center gap-2">
              <Badge variant="neutral">
                {sessions.length}/{maxSessions} active
              </Badge>
              <Button
                type="button"
                size="sm"
                variant="ghost"
                loading={telemetryLoading}
                onClick={() => void loadSecurityTelemetry()}
                icon={<RefreshCw className="w-3.5 h-3.5" />}
              >
                Refresh
              </Button>
            </div>
          </div>

          {telemetryError && (
            <p role="alert" className="text-xs text-[var(--status-error)]">
              {telemetryError}
            </p>
          )}

          <div className="space-y-2 max-h-60 overflow-y-auto pr-1">
            {sessions.length === 0 && !telemetryLoading && (
              <p className="text-xs text-[var(--text-muted)] py-2">No active sessions returned.</p>
            )}
            {sessions.map((sess) => (
              <div
                key={sess.id}
                className="flex items-center justify-between gap-3 rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-app)] p-2.5 text-xs"
              >
                <div className="min-w-0 space-y-0.5">
                  <div className="flex items-center gap-2">
                    <span className="font-medium text-[var(--text-primary)] truncate">
                      {sess.device_summary}
                    </span>
                    {sess.is_current && <Badge variant="accent">Current</Badge>}
                  </div>
                  <p className="text-[11px] text-[var(--text-muted)]">
                    IP: {sess.ip_address ?? 'unknown'} · Last seen: {formatTimestamp(sess.last_seen_at)}
                  </p>
                  <p className="text-[11px] text-[var(--text-muted)]">
                    Expires: {formatTimestamp(sess.expires_at)}
                  </p>
                </div>
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  loading={revokingId === sess.id}
                  onClick={() => void handleRevokeSession(sess)}
                  icon={<Trash2 className="w-3.5 h-3.5" />}
                >
                  Revoke
                </Button>
              </div>
            ))}
          </div>

          <div className="pt-1 border-t border-[var(--border-subtle)] flex items-center justify-between gap-2">
            <span className="text-[11px] text-[var(--text-muted)]">
              Revoke every active browser session immediately.
            </span>
            <Button
              type="button"
              size="sm"
              variant="secondary"
              loading={revokingAll}
              onClick={() => void handleRevokeAll()}
              icon={<LogOut className="w-3.5 h-3.5" />}
            >
              Revoke All Sessions
            </Button>
          </div>
        </section>

        {/* Recent Security Audit Events */}
        <section className="lg:col-span-2 space-y-3 rounded-[8px] border border-[var(--border-primary)] bg-[var(--bg-surface)] p-4">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-medium flex items-center gap-1.5">
              <Activity className="w-4 h-4 text-[var(--accent-primary)]" />
              Recent Security Events
            </h2>
            <Badge variant="neutral">{events.length} shown</Badge>
          </div>

          <div className="space-y-1.5 max-h-64 overflow-y-auto">
            {events.length === 0 && !telemetryLoading && (
              <p className="text-xs text-[var(--text-muted)] py-2">No recorded security events yet.</p>
            )}
            {events.map((ev) => (
              <div
                key={ev.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-app)] px-3 py-2 text-xs"
              >
                <div className="flex items-center gap-2 min-w-0">
                  <Badge variant={outcomeVariant(ev.outcome)}>{ev.outcome}</Badge>
                  <span className="font-mono text-[11.5px] text-[var(--text-primary)]">
                    {ev.event_type}
                  </span>
                  {ev.client_ip && (
                    <span className="text-[11px] text-[var(--text-muted)]">({ev.client_ip})</span>
                  )}
                </div>
                <span className="text-[11px] text-[var(--text-muted)]">
                  {formatTimestamp(ev.occurred_at)}
                </span>
              </div>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}
