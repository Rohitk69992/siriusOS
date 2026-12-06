import { lazy, Suspense, useState } from 'react';
import { useEffectiveMotion } from '@/hooks/useEffectiveMotion';
import { useWorkspacePreferences } from '@/hooks/useWorkspaceData';
import { resolveTheme } from '@/hooks/useThemeEffect';
import { SiriusOrbitalCanvasFallback } from './SiriusOrbitalCanvasFallback';

const LazyOrbitalWebGL = lazy(() =>
  import('./SiriusOrbitalWebGL').then((m) => ({ default: m.SiriusOrbitalWebGL })),
);

/**
 * Adaptive Sirius celestial orbital backdrop for LoginScreen:
 * - Lazy-loads WebGL 3D orbital sphere on capable desktop viewports
 * - Automatically falls back to lightweight 2D canvas on mobile, performance mode, or missing WebGL
 * - Remains quiet & static when motion is reduced or disabled
 */
export function SiriusCelestialBackdrop() {
  const { data: prefs } = useWorkspacePreferences();
  const {
    mode,
    pageVisible,
    isMobile,
    performanceMode,
    ambientEffects,
    interactive3d,
    webglSupported,
  } = useEffectiveMotion();

  const [webglFailed, setWebglFailed] = useState(false);
  const resolvedTheme = resolveTheme(prefs?.theme ?? 'dark');

  if (mode === 'off' && !ambientEffects) {
    return null;
  }

  const useWebGL =
    interactive3d &&
    !performanceMode &&
    !isMobile &&
    webglSupported &&
    !webglFailed &&
    mode !== 'off';

  return (
    <div
      aria-hidden="true"
      className="pointer-events-none fixed inset-0 flex items-center justify-center overflow-hidden"
    >
      <div
        className="relative h-[520px] w-[520px] sm:h-[640px] sm:w-[640px] opacity-65"
        style={{
          maskImage: 'radial-gradient(circle, black 35%, transparent 72%)',
          WebkitMaskImage: 'radial-gradient(circle, black 35%, transparent 72%)',
        }}
      >
        {useWebGL ? (
          <Suspense
            fallback={
              <SiriusOrbitalCanvasFallback
                mode={mode}
                pageVisible={pageVisible}
                resolvedTheme={resolvedTheme}
              />
            }
          >
            <LazyOrbitalWebGL
              mode={mode}
              pageVisible={pageVisible}
              resolvedTheme={resolvedTheme}
              performanceMode={performanceMode}
              onWebGLFailure={() => setWebglFailed(true)}
            />
          </Suspense>
        ) : (
          <SiriusOrbitalCanvasFallback
            mode={mode}
            pageVisible={pageVisible}
            resolvedTheme={resolvedTheme}
            interactive={!isMobile && !performanceMode}
          />
        )}
      </div>
    </div>
  );
}
