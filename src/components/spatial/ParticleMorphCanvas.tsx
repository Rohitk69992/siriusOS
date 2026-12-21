import { lazy, Suspense, useState } from 'react';
import { useEffectiveMotion } from '@/hooks/useEffectiveMotion';
import { useWorkspacePreferences } from '@/hooks/useWorkspaceData';
import { resolveTheme } from '@/hooks/useThemeEffect';
import type { ParticleFormation } from './formations';
import { ParticleMorph2DFallback } from './ParticleMorph2DFallback';

const LazyParticleMorphWebGL = lazy(() =>
  import('./ParticleMorphWebGL').then((m) => ({ default: m.ParticleMorphWebGL })),
);

export interface ParticleMorphCanvasProps {
  formation?: ParticleFormation;
  particleCount?: number;
  interactive?: boolean;
  driftSpeed?: number;
  opacity?: number;
  pointSize?: number;
  radiusScale?: number;
  allowInFocus?: boolean;
  className?: string;
}

/**
 * Reusable Celestial Particle Morph engine component.
 * Automatically honors user motion preference, OS prefers-reduced-motion,
 * Focus/Celestial/Immersive presentation mode, hardware particle budget,
 * and falls back gracefully to Canvas 2D when WebGL is unavailable or lost.
 */
export function ParticleMorphCanvas({
  formation = 'celestial_core',
  particleCount = 360,
  interactive = true,
  driftSpeed = 1,
  opacity = 0.84,
  pointSize = 6.2,
  radiusScale = 1,
  allowInFocus = false,
  className = '',
}: ParticleMorphCanvasProps) {
  const { data: prefs } = useWorkspacePreferences();
  const {
    mode,
    visualMode,
    osReduced,
    pageVisible,
    isMobile,
    allow3D,
    performanceMode,
    webglSupported,
    particleBudgetMultiplier,
  } = useEffectiveMotion();

  const [contextLost, setContextLost] = useState(false);

  const colorScheme = resolveTheme(prefs?.theme ?? 'dark');
  const budgetedCount = Math.max(
    96,
    Math.round(particleCount * (particleBudgetMultiplier > 0 ? particleBudgetMultiplier : isMobile ? 0.5 : 0.7)),
  );

  const shouldRenderStaticOnly =
    osReduced ||
    performanceMode ||
    mode === 'off' ||
    mode === 'reduced' ||
    (visualMode === 'focus' && !allowInFocus);

  const canUseWebGL =
    webglSupported &&
    !contextLost &&
    !shouldRenderStaticOnly &&
    allow3D;

  const fallback = (
    <ParticleMorph2DFallback
      formation={formation}
      particleCount={Math.min(budgetedCount, 240)}
      animate={!shouldRenderStaticOnly && pageVisible}
      opacity={shouldRenderStaticOnly ? opacity * 0.55 : opacity}
      radiusScale={radiusScale}
      colorScheme={colorScheme}
      className={className}
    />
  );

  if (!canUseWebGL) {
    return fallback;
  }

  return (
    <Suspense fallback={fallback}>
      <LazyParticleMorphWebGL
        formation={formation}
        particleCount={budgetedCount}
        interactive={interactive}
        driftSpeed={driftSpeed}
        opacity={opacity}
        pointSize={pointSize}
        radiusScale={radiusScale}
        colorScheme={colorScheme}
        pageVisible={pageVisible}
        onContextLost={() => setContextLost(true)}
        className={className}
      />
    </Suspense>
  );
}
