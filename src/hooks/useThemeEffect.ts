import { useEffect } from 'react';
import { useWorkspacePreferences } from '@/hooks/useWorkspaceData';
import { useUIStore } from '@/stores/useUIStore';
import { applyVisualModeToDocument, resolveEffectiveVisualMode } from '@/types/presentation';
import type { MotionPreference, ThemeMode } from '@/types/settings';

export function resolveTheme(mode: ThemeMode): 'dark' | 'light' {
  if (mode === 'system') {
    if (typeof window !== 'undefined' && window.matchMedia) {
      return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
    }
    return 'dark';
  }
  return mode;
}

export function applyAppearanceToDocument(opts: {
  theme: ThemeMode;
  density: string;
  textScale: string;
  reducedMotion: boolean;
  motionPreference?: MotionPreference;
  ambientEffects?: boolean;
  interactive3d?: boolean;
  performanceMode?: boolean;
}): void {
  const root = document.documentElement;
  const resolved = resolveTheme(opts.theme);
  root.classList.remove('dark', 'light');
  root.classList.add(resolved);
  root.dataset.theme = resolved;
  root.dataset.density = opts.density;
  root.dataset.textScale = opts.textScale;

  const effectiveMotion: MotionPreference =
    opts.motionPreference ?? (opts.reducedMotion ? 'reduced' : 'full');
  const osReduced =
    typeof window !== 'undefined' &&
    window.matchMedia &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  root.dataset.reducedMotion = String(
    opts.reducedMotion || effectiveMotion !== 'full' || osReduced,
  );
  root.dataset.motion = effectiveMotion;
  root.dataset.ambient = String(
    (opts.ambientEffects ?? true) && !opts.performanceMode && effectiveMotion !== 'off',
  );
  root.dataset.interactive3d = String(
    (opts.interactive3d ?? true) && !opts.performanceMode && effectiveMotion !== 'off',
  );
  root.dataset.performance = String(Boolean(opts.performanceMode));

  try {
    localStorage.setItem('siriusos.theme', opts.theme);
  } catch {
    // Ignore storage unavailability
  }

  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) {
    meta.setAttribute('content', resolved === 'dark' ? '#080A10' : '#EFF2F8');
  }
}

export function useThemeEffect(): void {
  const { data: prefs } = useWorkspacePreferences();
  const visualMode = useUIStore((s) => s.visualMode);

  useEffect(() => {
    const theme = prefs?.theme ?? 'dark';
    const density = prefs?.density ?? 'comfortable';
    const textScale = prefs?.textScale ?? 'standard';
    const reducedMotion = prefs?.reducedMotion ?? false;
    const motionPreference = prefs?.motionPreference ?? (reducedMotion ? 'reduced' : 'full');
    const ambientEffects = prefs?.ambientEffects ?? true;
    const interactive3d = prefs?.interactive3d ?? true;
    const performanceMode = prefs?.performanceMode ?? false;

    const osReduced =
      typeof window !== 'undefined' &&
      window.matchMedia &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    const effectiveVisualMode = resolveEffectiveVisualMode(
      visualMode,
      {
        motionPreference,
        reducedMotion,
        ambientEffects,
        interactive3d,
        performanceMode,
      },
      osReduced,
    );

    applyAppearanceToDocument({
      theme,
      density,
      textScale,
      reducedMotion,
      motionPreference,
      ambientEffects,
      interactive3d,
      performanceMode,
    });
    applyVisualModeToDocument(effectiveVisualMode);

    if (theme === 'system' && window.matchMedia) {
      const mql = window.matchMedia('(prefers-color-scheme: dark)');
      const onChange = () => {
        applyAppearanceToDocument({
          theme,
          density,
          textScale,
          reducedMotion,
          motionPreference,
          ambientEffects,
          interactive3d,
          performanceMode,
        });
      };
      mql.addEventListener('change', onChange);
      return () => mql.removeEventListener('change', onChange);
    }
  }, [prefs, visualMode]);
}
