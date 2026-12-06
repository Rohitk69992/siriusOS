import { motion } from 'motion/react';
import { useEffectiveMotion } from '@/hooks/useEffectiveMotion';

/**
 * Lightweight Sirius celestial geometric mark for navigation header and brand lockup.
 * Rotates subtly only when ambient effects & full motion are active and tab is visible.
 */
export function SiriusCelestialMark({
  size = 18,
  className = '',
  ambientRing = false,
}: {
  size?: number;
  className?: string;
  ambientRing?: boolean;
}) {
  const { mode, ambientEffects, pageVisible } = useEffectiveMotion();
  const shouldRotate = ambientRing && ambientEffects && mode === 'full' && pageVisible;

  return (
    <span
      className={`relative inline-flex items-center justify-center shrink-0 ${className}`}
      style={{ width: size, height: size }}
      aria-hidden="true"
    >
      <motion.svg
        width={size}
        height={size}
        viewBox="0 0 32 32"
        fill="none"
        animate={shouldRotate ? { rotate: 360 } : { rotate: 0 }}
        transition={
          shouldRotate
            ? { duration: 48, ease: 'linear', repeat: Infinity }
            : { duration: 0.2 }
        }
      >
        <ellipse
          cx="16"
          cy="16"
          rx="13"
          ry="5.5"
          transform="rotate(-28 16 16)"
          stroke="var(--accent-primary)"
          strokeOpacity="0.45"
          strokeWidth="1.2"
        />
        <ellipse
          cx="16"
          cy="16"
          rx="13"
          ry="5.5"
          transform="rotate(28 16 16)"
          stroke="#A78BFA"
          strokeOpacity="0.3"
          strokeWidth="1"
        />
      </motion.svg>
      <svg
        width={Math.round(size * 0.72)}
        height={Math.round(size * 0.72)}
        viewBox="0 0 32 32"
        fill="none"
        className="absolute inset-0 m-auto"
      >
        <path
          d="M16 4L19.2 12.8L28 16L19.2 19.2L16 28L12.8 19.2L4 16L12.8 12.8L16 4Z"
          stroke="var(--accent-primary)"
          strokeWidth="2.1"
          strokeLinejoin="round"
        />
        <circle cx="16" cy="16" r="2.2" fill="var(--text-primary)" />
      </svg>
    </span>
  );
}
