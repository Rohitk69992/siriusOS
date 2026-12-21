import { useId } from 'react';
import { motion } from 'motion/react';
import { useEffectiveMotion } from '@/hooks/useEffectiveMotion';

/**
 * Custom SiriusOS Celestial star & orbital constellation mark.
 * Uses unique SVG gradient IDs per instance so multiple marks on screen never collide.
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
  const gradId = useId();
  const { allowAmbient, pageVisible } = useEffectiveMotion();
  const shouldRotate = allowAmbient && pageVisible;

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
        <defs>
          <linearGradient id={gradId} x1="4" y1="4" x2="28" y2="28" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#A5B4FC" />
            <stop offset="52%" stopColor="#6366F1" />
            <stop offset="100%" stopColor="#67E8F9" />
          </linearGradient>
        </defs>
        <circle
          cx="16"
          cy="16"
          r="12.5"
          stroke={`url(#${gradId})`}
          strokeWidth="1.25"
          strokeDasharray={ambientRing ? '4 4' : '1.5 3.5'}
          opacity="0.72"
        />
        <ellipse
          cx="16"
          cy="16"
          rx="13.5"
          ry="5.5"
          transform="rotate(-24 16 16)"
          stroke="#67E8F9"
          strokeOpacity="0.48"
          strokeWidth="1"
        />
        <path
          d="M16 5.5L18.1 13.9L26.5 16L18.1 18.1L16 26.5L13.9 18.1L5.5 16L13.9 13.9L16 5.5Z"
          fill={`url(#${gradId})`}
        />
        <circle cx="16" cy="16" r="2.1" fill="#F1F5F9" />
      </motion.svg>
    </span>
  );
}
