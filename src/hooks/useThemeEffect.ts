import { useEffect } from 'react';
import { useWorkspacePreferences } from '@/hooks/useWorkspaceData';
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
  const motionMode: MotionPreference =
    opts.motionPreference ?? (opts.reducedMotion ? 'reduced' : 'full');

  root.classList.remove('dark', 'light');
  root.classList.add(resolved);
  root.dataset.theme = resolved;
  root.dataset.density = opts.density;
  root.dataset.textScale = opts.textScale;
  root.dataset.reducedMotion = String(motionMode !== 'full');
  root.dataset.motion = motionMode;
  root.dataset.ambient = String(Boolean(opts.ambientEffects ?? true) && !opts.performanceMode && motionMode !== 'off');
  root.dataset.interactive3d = String(Boolean(opts.interactive3d ?? true) && !opts.performanceMode && motionMode !== 'off');
  root.dataset.performance = String(Boolean(opts.performanceMode));

  const metaTheme = document.querySelector('meta[name="theme-color"]');
  if (metaTheme) {
    metaTheme.setAttribute('content', resolved === 'dark' ? '#101113' : '#FAFAFC');
  }

  try {
    localStorage.setItem('siriusos.theme', opts.theme);
  } catch {
    // Ignore storage unavailability
  }
}

export function useThemeEffect(): void {
  const { data: prefs } = useWorkspacePreferences();

  useEffect(() => {
    const theme = prefs?.theme ?? 'dark';
    const density = prefs?.density ?? 'default';
    const textScale = prefs?.textScale ?? 'md';
    const reducedMotion = prefs?.reducedMotion ?? false;
    const motionPreference = prefs?.motionPreference ?? (reducedMotion ? 'reduced' : 'full');
    const ambientEffects = prefs?.ambientEffects ?? true;
    const interactive3d = prefs?.interactive3d ?? true;
    const performanceMode = prefs?.performanceMode ?? false;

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

    if (theme === 'system' && window.matchMedia) {
      const mql = window.matchMedia('(prefers-color-scheme: dark)');
      const onChange = () =>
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
      mql.addEventListener('change', onChange);
      return () => mql.removeEventListener('change', onChange);
    }
    return undefined;
  }, [
    prefs?.theme,
    prefs?.density,
    prefs?.textScale,
    prefs?.reducedMotion,
    prefs?.motionPreference,
    prefs?.ambientEffects,
    prefs?.interactive3d,
    prefs?.performanceMode,
  ]);
}
