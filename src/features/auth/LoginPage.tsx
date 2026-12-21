import { useEffect, useMemo, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { motion } from 'motion/react';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Eye,
  EyeOff,
  KeyRound,
  Lock,
  RefreshCw,
  ShieldCheck,
  Terminal,
} from 'lucide-react';
import { SiriusCelestialMark } from '@/components/shared/SiriusCelestialMark';
import { Button } from '@/components/ui/Button';
import { useEffectiveMotion } from '@/hooks/useEffectiveMotion';
import { useThemeEffect } from '@/hooks/useThemeEffect';
import { assessPasswordStrength } from '@/services/auth/passwordPolicy';
import { useAuthStore } from '@/stores/useAuthStore';
import { MOTION_DURATIONS, MOTION_EASING } from '@/styles/motion';
import { SiriusCelestialBackdrop } from './SiriusCelestialBackdrop';

const STRENGTH_BAR_COLORS: Record<0 | 1 | 2 | 3 | 4, string> = {
  0: 'bg-[var(--border-primary)]',
  1: 'bg-[var(--status-error)]',
  2: 'bg-[var(--status-warning)]',
  3: 'bg-[var(--accent-primary)]',
  4: 'bg-[var(--status-success)]',
};

export function LoginPage() {
  useThemeEffect();
  const { mode } = useEffectiveMotion();
  const navigate = useNavigate();
  const location = useLocation();

  const initialized = useAuthStore((s) => s.initialized);
  const setupAvailable = useAuthStore((s) => s.setupAvailable);
  const passwordPolicy = useAuthStore((s) => s.passwordPolicy);
  const isVerifying = useAuthStore((s) => s.isVerifying);
  const isInitializing = useAuthStore((s) => s.isInitializing);
  const error = useAuthStore((s) => s.error);
  const errorCode = useAuthStore((s) => s.errorCode);
  const retryAfterSeconds = useAuthStore((s) => s.retryAfterSeconds);
  const logoutRevocationPending = useAuthStore((s) => s.logoutRevocationPending);
  const initializeAuth = useAuthStore((s) => s.initializeAuth);
  const completeSetup = useAuthStore((s) => s.completeSetup);
  const unlock = useAuthStore((s) => s.unlock);
  const retryServerLogout = useAuthStore((s) => s.retryServerLogout);
  const clearError = useAuthStore((s) => s.clearError);

  // Login state
  const [loginPassword, setLoginPassword] = useState('');
  const [showLoginPassword, setShowLoginPassword] = useState(false);

  // First-time setup state
  const [displayName, setDisplayName] = useState('');
  const [bootstrapToken, setBootstrapToken] = useState('');
  const [setupPassword, setSetupPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [showBootstrapToken, setShowBootstrapToken] = useState(false);
  const [showSetupPassword, setShowSetupPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);
  const [inputFocused, setInputFocused] = useState(false);
  const [clientValidationError, setClientValidationError] = useState<string | null>(null);
  const [setupJustCompleted, setSetupJustCompleted] = useState(false);
  const [retryCountdown, setRetryCountdown] = useState<number>(0);

  useEffect(() => {
    if (!retryAfterSeconds || retryAfterSeconds <= 0) {
      setRetryCountdown(0);
      return;
    }
    setRetryCountdown(retryAfterSeconds);
    const timer = window.setInterval(() => {
      setRetryCountdown((prev) => (prev > 1 ? prev - 1 : 0));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [retryAfterSeconds]);

  const strength = useMemo(
    () => assessPasswordStrength(setupPassword, passwordPolicy),
    [setupPassword, passwordPolicy],
  );

  const passwordsMatch =
    confirmPassword.length > 0 && setupPassword === confirmPassword;

  const redirectTo =
    (location.state as { from?: { pathname?: string } } | null)?.from?.pathname || '/';

  const isServiceUnavailable =
    errorCode === 'backend_unavailable' || errorCode === 'database_unavailable';
  const showSetupMode = !isServiceUnavailable && !initialized && setupAvailable;
  const showRestrictedSetupNotice = !isServiceUnavailable && !initialized && !setupAvailable;

  const activeError = clientValidationError ?? error;

  const handleLoginSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setClientValidationError(null);
    if (!loginPassword) {
      setClientValidationError('Enter your SiriusOS password to unlock.');
      return;
    }
    const candidate = loginPassword;
    const ok = await unlock(candidate);
    if (ok) {
      setLoginPassword('');
      setSetupJustCompleted(false);
      navigate(redirectTo, { replace: true });
    }
  };

  const handleSetupSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    clearError();
    setClientValidationError(null);

    if (!bootstrapToken.trim()) {
      setClientValidationError('Paste the bootstrap authorization token generated via the SiriusOS CLI.');
      return;
    }
    if (!strength.isValidForSubmission) {
      setClientValidationError(
        strength.guidance[0] ?? `Choose a password with at least ${passwordPolicy.minLength} characters.`,
      );
      return;
    }
    if (setupPassword !== confirmPassword) {
      setClientValidationError('Password and confirmation do not match.');
      return;
    }

    const ok = await completeSetup({
      bootstrap_token: bootstrapToken.trim(),
      display_name: displayName.trim(),
      password: setupPassword,
      confirm_password: confirmPassword,
    });

    if (ok) {
      setBootstrapToken('');
      setDisplayName('');
      setSetupPassword('');
      setConfirmPassword('');
      setLoginPassword('');
      setSetupJustCompleted(true);
    }
  };

  return (
    <div className="relative min-h-screen flex items-center justify-center celestial-atmosphere px-4 py-10 overflow-hidden">
      <SiriusCelestialBackdrop
        formation={showSetupMode || inputFocused ? 'orbital_system' : 'celestial_core'}
      />

      <motion.div
        initial={mode === 'full' ? { opacity: 0, y: 10 } : false}
        animate={{ opacity: 1, y: 0 }}
        transition={{
          duration: mode === 'off' ? 0 : MOTION_DURATIONS.panel,
          ease: MOTION_EASING.out,
        }}
        className={`relative z-10 w-full ${showSetupMode ? 'max-w-[464px]' : 'max-w-[424px]'} space-y-5`}
      >
        {/* SiriusOS Celestial Branding */}
        <div className="flex items-center justify-between gap-3 px-1">
          <div className="flex items-center gap-3.5">
            <span className="flex h-11 w-11 items-center justify-center rounded-[var(--radius-md)] border border-[var(--accent-border)] bg-[var(--bg-elevated)]/90 shadow-[var(--shadow-sm)]">
              <SiriusCelestialMark size={24} ambientRing />
            </span>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-[21px] font-semibold tracking-tight text-[var(--text-primary)] leading-none">
                  SiriusOS
                </h1>
                <span className="rounded-full border border-[var(--accent-border)] bg-[var(--accent-soft)] px-2 py-0.5 font-mono text-[9.5px] uppercase tracking-[0.12em] text-[var(--accent-starlight)]">
                  Celestial
                </span>
              </div>
              <p className="text-xs text-[var(--text-secondary)] mt-1">
                Private Personal Knowledge &amp; Productivity OS
              </p>
            </div>
          </div>
        </div>

        {/* Service / Database unavailable fail-closed state */}
        {isServiceUnavailable && (
          <div className="celestial-surface-modal rounded-[var(--radius-xl)] border-[rgba(248,113,113,0.42)] p-6 space-y-4">
            <div className="flex items-center gap-2 text-sm font-medium text-[var(--status-error)]">
              <AlertTriangle className="w-4 h-4 shrink-0" />
              <span>Authentication Service Unavailable</span>
            </div>
            <p role="alert" className="text-xs text-[var(--text-secondary)] leading-relaxed">
              {error}
            </p>
            <Button
              type="button"
              variant="secondary"
              size="md"
              loading={isInitializing}
              onClick={() => void initializeAuth(true)}
              className="w-full"
              icon={<RefreshCw className="w-4 h-4" />}
            >
              Retry Connection
            </Button>
          </div>
        )}

        {/* Remote / non-authorized host uninitialized notice */}
        {showRestrictedSetupNotice && (
          <div className="celestial-surface-modal rounded-[var(--radius-xl)] p-6 space-y-4">
            <div className="flex items-center gap-2 text-sm font-medium text-[var(--text-primary)]">
              <Lock className="w-4 h-4 text-[var(--accent-primary)] shrink-0" />
              <span>Workspace Not Initialized</span>
            </div>
            <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
              No SiriusOS owner account has been configured yet, and web bootstrap initialization
              is restricted to authorized local connections. Complete initialization from an
              authorized local session or the administrative host CLI.
            </p>
            <Button
              type="button"
              variant="secondary"
              size="md"
              loading={isInitializing}
              onClick={() => void initializeAuth(true)}
              className="w-full"
              icon={<RefreshCw className="w-4 h-4" />}
            >
              Refresh Status
            </Button>
          </div>
        )}

        {/* First-time owner bootstrap setup */}
        {showSetupMode && (
          <form
            onSubmit={handleSetupSubmit}
            className="celestial-surface-modal rounded-[var(--radius-xl)] p-6 space-y-4"
          >
            <div className="space-y-1">
              <div className="flex items-center gap-2 text-sm font-medium text-[var(--text-primary)]">
                <ShieldCheck className="w-4 h-4 text-[var(--accent-primary)]" aria-hidden="true" />
                <span>First-Time Owner Setup</span>
              </div>
              <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
                Create your own workspace password. SiriusOS stores only an Argon2id cryptographic
                hash in PostgreSQL.
              </p>
            </div>

            <div className="rounded-[8px] border border-[var(--accent-border)] bg-[var(--accent-soft)] p-3 text-xs space-y-1.5">
              <div className="flex items-center gap-1.5 font-medium text-[var(--accent-primary)]">
                <Terminal className="w-3.5 h-3.5 shrink-0" />
                <span>Local Bootstrap Authorization Required</span>
              </div>
              <p className="text-[var(--text-secondary)] leading-relaxed">
                Generate a single-use token from the host terminal inside{' '}
                <code className="rounded bg-[var(--bg-surface)] px-1 py-0.5 font-mono text-[11px]">
                  backend/
                </code>
                :
              </p>
              <code className="block rounded bg-[var(--bg-surface)] px-2 py-1 font-mono text-[11px] text-[var(--text-primary)] select-all">
                python -m app.cli generate-setup-token
              </code>
            </div>

            {/* Optional Display Name */}
            <div className="space-y-1.5">
              <label
                htmlFor="sirius-setup-display-name"
                className="block text-xs font-medium text-[var(--text-secondary)]"
              >
                Display Name <span className="text-[var(--text-muted)]">(optional)</span>
              </label>
              <input
                id="sirius-setup-display-name"
                type="text"
                autoComplete="off"
                maxLength={100}
                value={displayName}
                onChange={(e) => {
                  setDisplayName(e.target.value);
                  if (clientValidationError) setClientValidationError(null);
                  if (error) clearError();
                }}
                placeholder="Preferred workspace label"
                className="h-9 w-full rounded-[6px] border border-[var(--border-primary)] bg-[var(--bg-app)] px-3 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:border-[var(--accent-primary)] focus:outline-none"
              />
            </div>

            {/* Bootstrap Token */}
            <div className="space-y-1.5">
              <label
                htmlFor="sirius-setup-token"
                className="block text-xs font-medium text-[var(--text-secondary)]"
              >
                Bootstrap Authorization Token
              </label>
              <div className="relative">
                <input
                  id="sirius-setup-token"
                  type={showBootstrapToken ? 'text' : 'password'}
                  autoComplete="off"
                  spellCheck={false}
                  autoFocus
                  value={bootstrapToken}
                  onChange={(e) => {
                    setBootstrapToken(e.target.value);
                    if (clientValidationError) setClientValidationError(null);
                    if (error) clearError();
                  }}
                  placeholder="Paste single-use setup token"
                  className="h-9 w-full rounded-[6px] border border-[var(--border-primary)] bg-[var(--bg-app)] pl-3 pr-9 font-mono text-[12.5px] text-[var(--text-primary)] placeholder:font-sans placeholder:text-sm placeholder:text-[var(--text-muted)] focus:border-[var(--accent-primary)] focus:outline-none"
                />
                <button
                  type="button"
                  aria-label={showBootstrapToken ? 'Hide setup token' : 'Show setup token'}
                  onClick={() => setShowBootstrapToken((v) => !v)}
                  className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-1 text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
                >
                  {showBootstrapToken ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
            </div>

            {/* Create Password */}
            <div className="space-y-1.5">
              <label
                htmlFor="sirius-setup-password"
                className="block text-xs font-medium text-[var(--text-secondary)]"
              >
                Create Password
              </label>
              <div className="relative">
                <input
                  id="sirius-setup-password"
                  type={showSetupPassword ? 'text' : 'password'}
                  autoComplete="new-password"
                  maxLength={passwordPolicy.maxLength}
                  value={setupPassword}
                  onChange={(e) => {
                    setSetupPassword(e.target.value);
                    if (clientValidationError) setClientValidationError(null);
                    if (error) clearError();
                  }}
                  placeholder={`At least ${passwordPolicy.minLength} characters`}
                  aria-describedby="setup-password-policy"
                  className="h-9 w-full rounded-[6px] border border-[var(--border-primary)] bg-[var(--bg-app)] pl-3 pr-9 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:border-[var(--accent-primary)] focus:outline-none"
                />
                <button
                  type="button"
                  aria-label={showSetupPassword ? 'Hide password' : 'Show password'}
                  onClick={() => setShowSetupPassword((v) => !v)}
                  className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-1 text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
                >
                  {showSetupPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>

              {/* Strength meter & policy hints */}
              <div id="setup-password-policy" className="space-y-1.5 pt-1">
                <div className="flex items-center justify-between text-[11px]">
                  <span className="text-[var(--text-muted)]">
                    Strength: <span className="font-medium text-[var(--text-secondary)]">{strength.label}</span>
                  </span>
                  <span className="font-mono text-[var(--text-muted)]">
                    {strength.length}/{passwordPolicy.minLength}+ chars
                  </span>
                </div>
                <div className="grid grid-cols-4 gap-1">
                  {([1, 2, 3, 4] as const).map((tier) => (
                    <div
                      key={tier}
                      className={`h-1 rounded-full transition-colors ${
                        strength.score >= tier
                          ? STRENGTH_BAR_COLORS[strength.score]
                          : 'bg-[var(--border-primary)]'
                      }`}
                    />
                  ))}
                </div>
                <ul className="space-y-0.5 text-[11px] text-[var(--text-muted)]">
                  <li className={strength.meetsLength ? 'text-[var(--status-success)]' : ''}>
                    • Minimum {passwordPolicy.minLength} characters (spaces &amp; Unicode passphrases supported)
                  </li>
                  <li className={strength.notTrivialRepeat ? 'text-[var(--status-success)]' : ''}>
                    • Non-whitespace with varied characters (avoid repetitive patterns)
                  </li>
                </ul>
              </div>
            </div>

            {/* Confirm Password */}
            <div className="space-y-1.5">
              <label
                htmlFor="sirius-setup-confirm-password"
                className="block text-xs font-medium text-[var(--text-secondary)]"
              >
                Confirm Password
              </label>
              <div className="relative">
                <input
                  id="sirius-setup-confirm-password"
                  type={showConfirmPassword ? 'text' : 'password'}
                  autoComplete="new-password"
                  maxLength={passwordPolicy.maxLength}
                  value={confirmPassword}
                  onChange={(e) => {
                    setConfirmPassword(e.target.value);
                    if (clientValidationError) setClientValidationError(null);
                    if (error) clearError();
                  }}
                  placeholder="Re-enter your chosen password"
                  aria-invalid={confirmPassword.length > 0 && !passwordsMatch}
                  className="h-9 w-full rounded-[6px] border border-[var(--border-primary)] bg-[var(--bg-app)] pl-3 pr-9 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:border-[var(--accent-primary)] focus:outline-none"
                />
                <button
                  type="button"
                  aria-label={showConfirmPassword ? 'Hide confirmation password' : 'Show confirmation password'}
                  onClick={() => setShowConfirmPassword((v) => !v)}
                  className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-1 text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
                >
                  {showConfirmPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
              {confirmPassword.length > 0 && !passwordsMatch && (
                <p className="text-[11px] text-[var(--status-warning)]">Passwords do not match yet.</p>
              )}
            </div>

            {activeError && (
              <p role="alert" className="text-xs text-[var(--status-error)] leading-relaxed">
                {activeError}
                {retryCountdown > 0 ? ` (Retry in ${retryCountdown}s)` : ''}
              </p>
            )}

            <Button
              type="submit"
              variant="primary"
              size="md"
              loading={isVerifying}
              disabled={retryCountdown > 0}
              className="w-full"
              icon={<KeyRound className="w-4 h-4" />}
            >
              Initialize Workspace
            </Button>
          </form>
        )}

        {/* Normal Password-Only Owner Unlock */}
        {!isServiceUnavailable && initialized && (
          <form
            onSubmit={handleLoginSubmit}
            className="celestial-surface-modal rounded-[var(--radius-xl)] p-6 space-y-4"
          >
            <div className="flex items-center gap-2 text-sm font-medium text-[var(--text-primary)]">
              <Lock className="w-4 h-4 text-[var(--accent-primary)]" aria-hidden="true" />
              <span>Owner Access</span>
            </div>

            {setupJustCompleted && (
              <div
                role="status"
                className="flex items-start gap-2 rounded-[6px] border border-[var(--status-success)]/35 bg-[var(--status-success-soft)] p-2.5 text-xs text-[var(--status-success)]"
              >
                <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5" />
                <span>
                  Workspace initialized. Enter your newly created password to unlock SiriusOS.
                </span>
              </div>
            )}

            {logoutRevocationPending && error && (
              <div
                role="alert"
                className="rounded-[6px] border border-[var(--status-warning)]/45 bg-[var(--status-warning-soft)] p-3 space-y-2.5 text-xs text-[var(--status-warning)]"
              >
                <div className="flex items-start gap-2">
                  <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                  <span className="leading-relaxed">{error}</span>
                </div>
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  loading={isVerifying}
                  onClick={() => void retryServerLogout()}
                  icon={<RefreshCw className="w-3.5 h-3.5" />}
                >
                  Confirm Server Lockout
                </Button>
              </div>
            )}

            {errorCode === 'session_expired' && activeError && (
              <div
                role="status"
                className="rounded-[6px] border border-[var(--status-warning)]/35 bg-[var(--status-warning-soft)] p-2.5 text-xs text-[var(--status-warning)]"
              >
                {activeError}
              </div>
            )}

            <div className="space-y-1.5">
              <label
                htmlFor="sirius-owner-password"
                className="block text-xs font-medium text-[var(--text-secondary)]"
              >
                Workspace Password
              </label>
              <div className="relative">
                <input
                  id="sirius-owner-password"
                  type={showLoginPassword ? 'text' : 'password'}
                  autoComplete="current-password"
                  autoFocus
                  value={loginPassword}
                  onFocus={() => setInputFocused(true)}
                  onBlur={() => setInputFocused(false)}
                  onChange={(e) => {
                    setLoginPassword(e.target.value);
                    if (clientValidationError) setClientValidationError(null);
                    if (error) clearError();
                  }}
                  placeholder="Enter your workspace password"
                  aria-invalid={Boolean(
                    activeError &&
                      errorCode !== 'session_expired' &&
                      errorCode !== 'logout_revocation_pending',
                  )}
                  aria-describedby={activeError ? 'login-error' : undefined}
                  className={`h-9.5 w-full rounded-[6px] border bg-[var(--bg-app)] pl-3 pr-9 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:border-[var(--accent-primary)] focus:outline-none ${
                    activeError &&
                    errorCode !== 'session_expired' &&
                    errorCode !== 'logout_revocation_pending'
                      ? 'border-[var(--status-error)]'
                      : 'border-[var(--border-primary)]'
                  }`}
                />
                <button
                  type="button"
                  aria-label={showLoginPassword ? 'Hide password' : 'Show password'}
                  onClick={() => setShowLoginPassword((v) => !v)}
                  className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-1 text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
                >
                  {showLoginPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
              {activeError &&
                errorCode !== 'session_expired' &&
                errorCode !== 'logout_revocation_pending' && (
                  <p id="login-error" role="alert" className="text-xs text-[var(--status-error)]">
                    {activeError}
                    {retryCountdown > 0 ? ` (Wait ${retryCountdown}s)` : ''}
                  </p>
                )}
            </div>

            <Button
              type="submit"
              variant="primary"
              size="md"
              loading={isVerifying}
              disabled={retryCountdown > 0}
              className="w-full"
              icon={<ArrowRight className="w-4 h-4" />}
            >
              Unlock Workspace
            </Button>

            <p className="text-[11px] text-[var(--text-muted)] text-center leading-relaxed">
              Lost password? Recover access from host terminal via{' '}
              <code className="font-mono text-[10.5px]">python -m app.cli reset-owner-password</code>
            </p>
          </form>
        )}
      </motion.div>
    </div>
  );
}
