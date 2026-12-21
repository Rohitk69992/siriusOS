import { useEffect, useState } from 'react';
import { useWorkspacePreferences } from '@/hooks/useWorkspaceData';
import { useUIStore } from '@/stores/useUIStore';
import { resolveEffectiveVisualMode, type CelestialVisualMode } from '@/types/presentation';
import type { MotionPreference } from '@/types/settings';

export function usePrefersOsReducedMotion(): boolean {
  const [reduced, setReduced] = useState(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return false;
    return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  });

  useEffect(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return;
    const mql = window.matchMedia('(prefers-reduced-motion: reduce)');
    const onChange = () => setReduced(mql.matches);
    onChange();
    mql.addEventListener('change', onChange);
    return () => mql.removeEventListener('change', onChange);
  }, []);

  return reduced;
}

export function usePageVisibility(): boolean {
  const [visible, setVisible] = useState(() =>
    typeof document === 'undefined' ? true : !document.hidden,
  );

  useEffect(() => {
    const onVisibility = () => setVisible(!document.hidden);
    document.addEventListener('visibilitychange', onVisibility);
    return () => document.removeEventListener('visibilitychange', onVisibility);
  }, []);

  return visible;
}

export function useIsMobileViewport(): boolean {
  const [mobile, setMobile] = useState(() =>
    typeof window === 'undefined' ? false : window.innerWidth < 768,
  );

  useEffect(() => {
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
      canvas.getContext('webgl2', { failIfMajorPerformanceCaveat: false }) ||
      canvas.getContext('webgl', { failIfMajorPerformanceCaveat: false }) ||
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
  visualMode: CelestialVisualMode;
  osReduced: boolean;
  pageVisible: boolean;
  isMobile: boolean;
  allowAmbient: boolean;
  allow3D: boolean;
  performanceMode: boolean;
  ambientEffects: boolean;
  interactive3d: boolean;
  webglSupported: boolean;
  particleBudgetMultiplier: number;
}

export function useEffectiveMotion(): EffectiveVisualState {
  const { data: prefs } = useWorkspacePreferences();
  const explicitVisualMode = useUIStore((s) => s.visualMode);
  const osReduced = usePrefersOsReducedMotion();
  const pageVisible = usePageVisibility();
  const isMobile = useIsMobileViewport();

  const rawMode: MotionPreference =
    prefs?.motionPreference ?? (prefs?.reducedMotion ? 'reduced' : 'full');
  const performanceMode = prefs?.performanceMode ?? false;
  const ambientEffects = prefs?.ambientEffects ?? true;
  const interactive3d = prefs?.interactive3d ?? true;

  const effectiveVisualMode = resolveEffectiveVisualMode(
    explicitVisualMode,
    prefs
      ? {
          motionPreference: rawMode,
          reducedMotion: prefs.reducedMotion,
          ambientEffects,
          interactive3d,
          performanceMode,
        }
      : undefined,
    osReduced,
  );

  const effectiveMode: MotionPreference =
    osReduced || performanceMode || rawMode === 'off'
      ? 'off'
      : effectiveVisualMode === 'focus' && rawMode === 'full'
        ? 'reduced'
        : rawMode;

  const allowAmbient =
    effectiveVisualMode !== 'focus' &&
    effectiveMode === 'full' &&
    ambientEffects &&
    !performanceMode;
  const allow3D =
    effectiveVisualMode !== 'focus' &&
    effectiveMode !== 'off' &&
    interactive3d &&
    !performanceMode &&
    !osReduced;

  const particleBudgetMultiplier =
    effectiveVisualMode === 'focus' || effectiveMode === 'off'
      ? 0
      : effectiveVisualMode === 'immersive'
        ? isMobile
          ? 0.85
          : 1.25
        : isMobile
          ? 0.65
          : 1;

  return {
    mode: effectiveMode,
    visualMode: effectiveVisualMode,
    osReduced,
    pageVisible,
    isMobile,
    allowAmbient,
    allow3D,
    performanceMode,
    ambientEffects,
    interactive3d,
    webglSupported: isWebGLAvailable(),
    particleBudgetMultiplier,
  };
}
