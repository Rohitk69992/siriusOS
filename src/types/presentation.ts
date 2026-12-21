import type { MotionPreference, WorkspacePreferences } from './settings';

export type CelestialVisualMode = 'focus' | 'celestial' | 'immersive';

const VISUAL_MODE_STORAGE_KEY = 'siriusos.visual_mode';
const CONTEXT_RAIL_PREF_KEY = 'siriusos.context_rail_prefs';

export interface ContextRailUserPrefs {
  collapsed?: boolean;
  width?: number;
}

export function readStoredVisualMode(): CelestialVisualMode {
  if (typeof window === 'undefined') return 'celestial';
  try {
    const raw = window.localStorage.getItem(VISUAL_MODE_STORAGE_KEY);
    if (raw === 'focus' || raw === 'celestial' || raw === 'immersive') {
      return raw;
    }
  } catch {
    // Ignore storage unavailability
  }
  return 'celestial';
}

export function persistVisualMode(mode: CelestialVisualMode): void {
  if (typeof window === 'undefined') return;
  try {
    window.localStorage.setItem(VISUAL_MODE_STORAGE_KEY, mode);
  } catch {
    // Ignore storage unavailability
  }
}

export function applyVisualModeToDocument(mode: CelestialVisualMode): void {
  if (typeof document === 'undefined') return;
  document.documentElement.dataset.visualMode = mode;
}

/**
 * Resolves the effective visual presentation mode from explicit selection and
 * authoritative accessibility / performance constraints.
 */
export function resolveEffectiveVisualMode(
  explicitMode: CelestialVisualMode,
  prefs?: Pick<WorkspacePreferences, 'motionPreference' | 'reducedMotion' | 'performanceMode' | 'ambientEffects' | 'interactive3d'> | null,
  osReducedMotion = false,
): CelestialVisualMode {
  if (osReducedMotion) return 'focus';
  if (prefs) {
    if (prefs.performanceMode || prefs.reducedMotion || prefs.motionPreference === 'off') {
      return 'focus';
    }
    if (prefs.motionPreference === 'reduced' && explicitMode === 'immersive') {
      return 'celestial';
    }
    if (!prefs.ambientEffects && !prefs.interactive3d && explicitMode !== 'focus') {
      return 'focus';
    }
  }
  return explicitMode;
}

/**
 * Maps a high-level Celestial presentation mode into the existing
 * WorkspacePreferences fields without changing any backend schema.
 */
export function visualModeToPreferencePatch(
  mode: CelestialVisualMode,
): {
  motionPreference: MotionPreference;
  reducedMotion: boolean;
  ambientEffects: boolean;
  interactive3d: boolean;
  performanceMode: boolean;
} {
  if (mode === 'focus') {
    return {
      motionPreference: 'reduced',
      reducedMotion: false,
      ambientEffects: false,
      interactive3d: false,
      performanceMode: true,
    };
  }
  if (mode === 'immersive') {
    return {
      motionPreference: 'full',
      reducedMotion: false,
      ambientEffects: true,
      interactive3d: true,
      performanceMode: false,
    };
  }
  return {
    motionPreference: 'full',
    reducedMotion: false,
    ambientEffects: true,
    interactive3d: true,
    performanceMode: false,
  };
}

export function readStoredContextRailPrefs(): ContextRailUserPrefs {
  if (typeof window === 'undefined') return {};
  try {
    const raw = window.localStorage.getItem(CONTEXT_RAIL_PREF_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw) as ContextRailUserPrefs;
    return {
      collapsed: typeof parsed.collapsed === 'boolean' ? parsed.collapsed : undefined,
      width:
        typeof parsed.width === 'number' && Number.isFinite(parsed.width)
          ? Math.min(440, Math.max(260, parsed.width))
          : undefined,
    };
  } catch {
    return {};
  }
}

export function persistContextRailPrefs(next: ContextRailUserPrefs): void {
  if (typeof window === 'undefined') return;
  try {
    const existing = readStoredContextRailPrefs();
    window.localStorage.setItem(CONTEXT_RAIL_PREF_KEY, JSON.stringify({ ...existing, ...next }));
  } catch {
    // Ignore storage unavailability
  }
}
