import type { MotionPreference } from '@/types/settings';

export const MOTION_DURATIONS = {
  micro: 0.13,
  base: 0.21,
  panel: 0.29,
  spatial: 0.42,
} as const;

export const MOTION_EASING = {
  out: [0.22, 1, 0.36, 1] as const,
  inOut: [0.4, 0, 0.2, 1] as const,
  gentle: [0.16, 1, 0.3, 1] as const,
};

export const MOTION_SPRINGS = {
  crisp: { type: 'spring' as const, stiffness: 420, damping: 32, mass: 0.85 },
  soft: { type: 'spring' as const, stiffness: 260, damping: 28, mass: 0.95 },
  spatial: { type: 'spring' as const, stiffness: 200, damping: 24, mass: 1.05 },
  navIndicator: { type: 'spring' as const, stiffness: 380, damping: 32, mass: 0.8 },
};

export function getRouteTransition(mode: MotionPreference) {
  if (mode === 'off') {
    return {
      initial: false as const,
      animate: { opacity: 1 },
      exit: { opacity: 1 },
      transition: { duration: 0 },
    };
  }
  if (mode === 'reduced') {
    return {
      initial: { opacity: 0.85 },
      animate: { opacity: 1 },
      exit: { opacity: 0.85 },
      transition: { duration: MOTION_DURATIONS.micro, ease: MOTION_EASING.out },
    };
  }
  return {
    initial: { opacity: 0, y: 6 },
    animate: { opacity: 1, y: 0 },
    exit: { opacity: 0, y: -4 },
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
  if (mode !== 'full') {
    return {};
  }
  return {
    whileTap: { scale: 0.98 },
    transition: { duration: MOTION_DURATIONS.micro, ease: MOTION_EASING.out },
  };
}
