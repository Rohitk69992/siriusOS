import { useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { motion } from 'motion/react';
import { ArrowRight, Eye, EyeOff, Info, Lock } from 'lucide-react';
import { SiriusCelestialMark } from '@/components/shared/SiriusCelestialMark';
import { Button } from '@/components/ui/Button';
import { useEffectiveMotion } from '@/hooks/useEffectiveMotion';
import { useThemeEffect } from '@/hooks/useThemeEffect';
import { DEMO_ACCESS_PASSCODE } from '@/services/mock/authService';
import { useAuthStore } from '@/stores/useAuthStore';
import { MOTION_DURATIONS, MOTION_EASING } from '@/styles/motion';
import { SiriusCelestialBackdrop } from './SiriusCelestialBackdrop';

export function LoginPage() {
  useThemeEffect();
  const { mode } = useEffectiveMotion();
  const navigate = useNavigate();
  const location = useLocation();
  const unlock = useAuthStore((s) => s.unlock);
  const isVerifying = useAuthStore((s) => s.isVerifying);
  const error = useAuthStore((s) => s.error);
  const clearError = useAuthStore((s) => s.clearError);

  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);

  const redirectTo =
    (location.state as { from?: { pathname?: string } } | null)?.from?.pathname || '/';

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const ok = await unlock(password);
    if (ok) {
      navigate(redirectTo, { replace: true });
    }
  };

  return (
    <div className="relative min-h-screen flex items-center justify-center bg-[var(--bg-app)] px-4 py-10 overflow-hidden">
      <SiriusCelestialBackdrop />

      <motion.div
        initial={mode === 'full' ? { opacity: 0, y: 8 } : false}
        animate={{ opacity: 1, y: 0 }}
        transition={{
          duration: mode === 'off' ? 0 : MOTION_DURATIONS.panel,
          ease: MOTION_EASING.out,
        }}
        className="relative z-10 w-full max-w-[400px] space-y-5"
      >
        {/* Branding */}
        <div className="flex items-center gap-3">
          <span className="flex h-10 w-10 items-center justify-center rounded-[8px] border border-[var(--border-primary)] bg-[var(--bg-surface)]/90">
            <SiriusCelestialMark size={22} ambientRing />
          </span>
          <div>
            <h1 className="text-[20px] font-semibold tracking-tight text-[var(--text-primary)]">
              SiriusOS
            </h1>
            <p className="text-xs text-[var(--text-secondary)]">
              Private Personal Knowledge &amp; Productivity OS
            </p>
          </div>
        </div>

        {/* Prototype warning banner */}
        <div className="rounded-[8px] border border-[var(--accent-border)] bg-[var(--accent-soft)] p-3 text-xs text-[var(--text-primary)] space-y-1">
          <div className="flex items-center gap-1.5 font-semibold text-[var(--accent-primary)]">
            <Info className="w-3.5 h-3.5 shrink-0" />
            <span>Phase 1 Frontend Prototype</span>
          </div>
          <p className="text-[var(--text-secondary)] leading-relaxed">
            Simulated owner route guard only. Do not enter a real personal password. Browser
            IndexedDB records are not encrypted by this preview lock screen.
          </p>
          <p className="font-mono text-[11.5px] text-[var(--text-primary)] pt-0.5">
            Demo Passcode: <code className="rounded bg-[var(--bg-surface)] px-1.5 py-0.5">{DEMO_ACCESS_PASSCODE}</code>
          </p>
        </div>

        {/* Login card */}
        <form
          onSubmit={handleSubmit}
          className="rounded-[10px] border border-[var(--border-primary)] bg-[var(--bg-surface)]/92 backdrop-blur-[6px] p-5 space-y-4 shadow-[var(--shadow-md)]"
        >
          <div className="flex items-center gap-2 text-sm font-medium text-[var(--text-primary)]">
            <Lock className="w-4 h-4 text-[var(--accent-primary)]" aria-hidden="true" />
            <span>Owner Access</span>
          </div>

          <div className="space-y-1.5">
            <label
              htmlFor="sirius-owner-password"
              className="block text-xs font-medium text-[var(--text-secondary)]"
            >
              Workspace Passcode
            </label>
            <div className="relative">
              <input
                id="sirius-owner-password"
                type={showPassword ? 'text' : 'password'}
                autoComplete="current-password"
                autoFocus
                value={password}
                onChange={(e) => {
                  setPassword(e.target.value);
                  if (error) clearError();
                }}
                placeholder="Enter demonstration passcode"
                aria-invalid={Boolean(error)}
                aria-describedby={error ? 'login-error' : undefined}
                className={`h-9.5 w-full rounded-[6px] border bg-[var(--bg-app)] pl-3 pr-9 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:border-[var(--accent-primary)] focus:outline-none ${
                  error ? 'border-[var(--status-error)]' : 'border-[var(--border-primary)]'
                }`}
              />
              <button
                type="button"
                aria-label={showPassword ? 'Hide passcode' : 'Show passcode'}
                onClick={() => setShowPassword((v) => !v)}
                className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-1 text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
              >
                {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
              </button>
            </div>
            {error && (
              <p id="login-error" role="alert" className="text-xs text-[var(--status-error)]">
                {error}
              </p>
            )}
          </div>

          <div className="flex flex-col gap-2">
            <Button
              type="submit"
              variant="primary"
              size="md"
              loading={isVerifying}
              className="w-full"
              icon={<ArrowRight className="w-4 h-4" />}
            >
              Unlock Workspace
            </Button>
            <button
              type="button"
              onClick={() => {
                setPassword(DEMO_ACCESS_PASSCODE);
                clearError();
              }}
              className="text-xs text-[var(--text-muted)] hover:text-[var(--accent-primary)] cursor-pointer text-center py-1"
            >
              Fill demonstration passcode ({DEMO_ACCESS_PASSCODE})
            </button>
          </div>
        </form>
      </motion.div>
    </div>
  );
}
