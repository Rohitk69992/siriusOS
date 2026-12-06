import type { MotionPreference } from '@/types/settings';

/**
 * Centralized SiriusOS motion timing & spring tokens.
 * - micro (80-150ms): button press, checkmark, icon state, badge transition
 * - base (150-250ms): route fade/shift, row insertion, expandable list, toast
 * - panel (200-350ms): dialogs, command palette, mobile drawer, right inspector
 */
export const MOTION_DURATIONS = {
  micro: 0.12,
  base: 0.18,
  panel: 0.24,
  ambient: 0.45,
} as const;

export const MOTION_EASING = {
  out: [0.16, 1, 0.3, 1] as const,
  inOut: [0.4, 0, 0.2, 1] as const,
  exit: [0.2, 0, 0, 1] as const,
} as const;

export const MOTION_SPRINGS = {
  crisp: { type: 'spring' as const, stiffness: 480, damping: 36, mass: 0.75 },
  soft: { type: 'spring' as const, stiffness: 320, damping: 30, mass: 0.9 },
  navIndicator: { type: 'spring' as const, stiffness: 520, damping: 38, mass: 0.65 },
  checkmark: { type: 'spring' as const, stiffness: 560, damping: 28, mass: 0.6 },
} as const;

export function getRouteTransition(mode: MotionPreference) {
  if (mode === 'off') {
    return {
      initial: false as const,
      animate: { opacity: 1, y: 0 },
      exit: { opacity: 1, y: 0 },
      transition: { duration: 0 },
    };
  }
  if (mode === 'reduced') {
    return {
      initial: { opacity: 0 },
      animate: { opacity: 1 },
      exit: { opacity: 0 },
      transition: { duration: MOTION_DURATIONS.micro, ease: MOTION_EASING.out },
    };
  }
  return {
    initial: { opacity: 0, y: 5 },
    animate: { opacity: 1, y: 0 },
    exit: { opacity: 0, y: -3 },
    transition: { duration: MOTION_DURATIONS.base, ease: MOTION_EASING.out },
  };
}

export function getPanelTransition(mode: MotionPreference) {
  if (mode === 'off') {
    return { duration: 0 };
  }
  if (mode === 'reduced') {
    return { duration: MOTION_DURATIONS.micro, ease: MOTION_EASING.out };
  }
  return { duration: MOTION_DURATIONS.panel, ease: MOTION_EASING.out };
}

export function getMicroPressProps(mode: MotionPreference) {
  if (mode !== 'full') return {};
  return {
    whileTap: { scale: 0.98 },
    transition: { duration: MOTION_DURATIONS.micro, ease: MOTION_EASING.out },
  };
}
