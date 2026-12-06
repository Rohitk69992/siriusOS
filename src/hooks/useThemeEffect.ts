import { useEffect } from 'react';
import { useWorkspacePreferences } from '@/hooks/useWorkspaceData';
import type { ThemeMode } from '@/types/settings';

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
}): void {
  const root = document.documentElement;
  const resolved = resolveTheme(opts.theme);
  root.classList.remove('dark', 'light');
  root.classList.add(resolved);
  root.dataset.theme = resolved;
  root.dataset.density = opts.density;
  root.dataset.textScale = opts.textScale;
  root.dataset.reducedMotion = String(Boolean(opts.reducedMotion));

  const metaTheme = document.querySelector('meta[name="theme-color"]');
  if (metaTheme) {
    metaTheme.setAttribute('content', resolved === 'dark' ? '#101113' : '#F6F7F9');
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

    applyAppearanceToDocument({ theme, density, textScale, reducedMotion });

    if (theme === 'system' && window.matchMedia) {
      const mql = window.matchMedia('(prefers-color-scheme: dark)');
      const onChange = () =>
        applyAppearanceToDocument({ theme, density, textScale, reducedMotion });
      mql.addEventListener('change', onChange);
      return () => mql.removeEventListener('change', onChange);
    }
    return undefined;
  }, [prefs?.theme, prefs?.density, prefs?.textScale, prefs?.reducedMotion]);
}
