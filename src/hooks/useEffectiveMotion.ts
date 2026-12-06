import { useEffect, useState } from 'react';
import { useWorkspacePreferences } from '@/hooks/useWorkspaceData';
import type { MotionPreference } from '@/types/settings';

export function usePrefersOsReducedMotion(): boolean {
  const [reduced, setReduced] = useState(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return false;
    return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  });

  useEffect(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return;
    const mql = window.matchMedia('(prefers-reduced-motion: reduce)');
    setReduced(mql.matches);
    const handler = (ev: MediaQueryListEvent) => setReduced(ev.matches);
    mql.addEventListener('change', handler);
    return () => mql.removeEventListener('change', handler);
  }, []);

  return reduced;
}

export function usePageVisibility(): boolean {
  const [visible, setVisible] = useState(() =>
    typeof document === 'undefined' ? true : !document.hidden,
  );

  useEffect(() => {
    if (typeof document === 'undefined') return;
    const onChange = () => setVisible(!document.hidden);
    document.addEventListener('visibilitychange', onChange);
    return () => document.removeEventListener('visibilitychange', onChange);
  }, []);

  return visible;
}

export function useIsMobileViewport(): boolean {
  const [mobile, setMobile] = useState(() =>
    typeof window === 'undefined' ? false : window.innerWidth < 768,
  );

  useEffect(() => {
    if (typeof window === 'undefined') return;
    const onResize = () => setMobile(window.innerWidth < 768);
    window.addEventListener('resize', onResize, { passive: true });
    return () => window.removeEventListener('resize', onResize);
  }, []);

  return mobile;
}

let cachedWebGLSupport: boolean | null = null;

/**
 * Checks whether WebGL context creation succeeds on this device/environment.
 */
export function isWebGLAvailable(): boolean {
  if (cachedWebGLSupport !== null) return cachedWebGLSupport;
  if (typeof window === 'undefined' || typeof document === 'undefined') {
    cachedWebGLSupport = false;
    return false;
  }
  try {
    const canvas = document.createElement('canvas');
    const gl =
      canvas.getContext('webgl2', { powerPreference: 'default', failIfMajorPerformanceCaveat: false }) ||
      canvas.getContext('webgl') ||
      canvas.getContext('experimental-webgl');
    cachedWebGLSupport = Boolean(gl);
    return cachedWebGLSupport;
  } catch {
    cachedWebGLSupport = false;
    return false;
  }
}

export interface EffectiveVisualState {
  mode: MotionPreference;
  osReduced: boolean;
  pageVisible: boolean;
  isMobile: boolean;
  performanceMode: boolean;
  ambientEffects: boolean;
  interactive3d: boolean;
  webglSupported: boolean;
}

export function useEffectiveMotion(): EffectiveVisualState {
  const { data: prefs } = useWorkspacePreferences();
  const osReduced = usePrefersOsReducedMotion();
  const pageVisible = usePageVisibility();
  const isMobile = useIsMobileViewport();

  const rawPref: MotionPreference =
    prefs?.motionPreference ?? (prefs?.reducedMotion ? 'reduced' : 'full');

  // OS reduced-motion overrides 'full' down to 'reduced' while preserving 'off'
  const effectiveMode: MotionPreference =
    rawPref === 'off' ? 'off' : osReduced || rawPref === 'reduced' ? 'reduced' : 'full';

  const performanceMode = Boolean(prefs?.performanceMode);
  const ambientEffects =
    effectiveMode !== 'off' && !performanceMode && (prefs?.ambientEffects ?? true);
  const interactive3d =
    effectiveMode !== 'off' && !performanceMode && (prefs?.interactive3d ?? true);

  return {
    mode: effectiveMode,
    osReduced,
    pageVisible,
    isMobile,
    performanceMode,
    ambientEffects,
    interactive3d,
    webglSupported: isWebGLAvailable(),
  };
}
