import { ParticleMorphCanvas } from '@/components/spatial/ParticleMorphCanvas';
import type { ParticleFormation } from '@/components/spatial/formations';
import { useEffectiveMotion } from '@/hooks/useEffectiveMotion';

/**
 * Ambient Celestial Particle Morph backdrop for authentication & spatial focus states.
 * Automatically honors reduced-motion, Focus mode, WebGL capability, and background visibility.
 */
export function SiriusCelestialBackdrop({
  formation = 'celestial_core',
}: {
  formation?: ParticleFormation;
}) {
  const { visualMode, mode } = useEffectiveMotion();

  return (
    <div
      className="pointer-events-none fixed inset-0 overflow-hidden"
      aria-hidden="true"
    >
      {/* Subtle atmospheric radial starlight vignette */}
      <div
        className="absolute inset-0"
        style={{
          background:
            visualMode === 'focus'
              ? 'radial-gradient(circle at 50% 42%, rgba(99, 102, 241, 0.06) 0%, transparent 62%)'
              : 'radial-gradient(62% 52% at 50% 42%, rgba(99, 102, 241, 0.14) 0%, rgba(167, 139, 250, 0.05) 42%, transparent 74%), radial-gradient(36% 32% at 78% 22%, rgba(103, 232, 249, 0.08) 0%, transparent 70%)',
        }}
      />

      {/* Precision Particle Morph Engine */}
      <div className="absolute inset-0 flex items-center justify-center">
        <div className="w-[min(92vw,760px)] h-[min(78vh,640px)] opacity-95">
          <ParticleMorphCanvas
            formation={formation}
            particleCount={mode === 'full' ? 460 : 200}
            interactive={mode === 'full'}
            driftSpeed={0.82}
            opacity={0.86}
            pointSize={6.4}
            radiusScale={1.06}
            allowInFocus
          />
        </div>
      </div>

      {/* Delicate celestial meridian crosshair accents */}
      {visualMode !== 'focus' && (
        <svg
          className="absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 w-[580px] h-[580px] max-w-[92vw] max-h-[92vw] opacity-[0.14]"
          viewBox="0 0 400 400"
          fill="none"
        >
          <circle
            cx="200"
            cy="200"
            r="176"
            stroke="#A5B4FC"
            strokeWidth="0.7"
            strokeDasharray="3 7"
          />
          <circle cx="200" cy="200" r="128" stroke="#67E8F9" strokeWidth="0.55" />
          <line x1="18" y1="200" x2="382" y2="200" stroke="#6366F1" strokeWidth="0.45" />
          <line x1="200" y1="18" x2="200" y2="382" stroke="#6366F1" strokeWidth="0.45" />
        </svg>
      )}
    </div>
  );
}
