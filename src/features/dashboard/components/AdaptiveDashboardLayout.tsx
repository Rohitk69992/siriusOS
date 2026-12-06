import { useEffect, useRef, useState, type ReactNode } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import { useEffectiveMotion } from '@/hooks/useEffectiveMotion';
import { MOTION_DURATIONS, MOTION_EASING } from '@/styles/motion';

export interface AdaptiveDashboardLayoutProps {
  railCollapsed: boolean;
  railWidth: number;
  isDraggingRail?: boolean;
  primary: ReactNode;
  renderRail: (docked: boolean) => ReactNode;
}

const DOCK_THRESHOLD_PX = 900;

/**
 * Container-aware hybrid workspace layout:
 * - Uses ResizeObserver on the actual workspace width (adapting when sidebar or global
 *   RightInspector changes available horizontal space, not only viewport width).
 * - Docks UtilityRail (~25-30% width, clamped cleanly) alongside PrimaryWorkspace (~70-75%)
 *   when containerWidth >= 900px; stacks seamlessly below on narrower tablet/mobile containers.
 */
export function AdaptiveDashboardLayout({
  railCollapsed,
  railWidth,
  isDraggingRail = false,
  primary,
  renderRail,
}: AdaptiveDashboardLayoutProps) {
  const { mode } = useEffectiveMotion();
  const containerRef = useRef<HTMLDivElement>(null);
  const [measuredWidth, setMeasuredWidth] = useState<number>(0);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const updateWidth = (w: number) => {
      if (w > 0) setMeasuredWidth(Math.round(w));
    };

    updateWidth(el.clientWidth);

    if (typeof ResizeObserver !== 'undefined') {
      const ro = new ResizeObserver((entries) => {
        for (const entry of entries) {
          updateWidth(entry.contentRect.width);
        }
      });
      ro.observe(el);
      return () => ro.disconnect();
    }

    const onResize = () => updateWidth(el.clientWidth);
    window.addEventListener('resize', onResize, { passive: true });
    return () => window.removeEventListener('resize', onResize);
  }, []);

  // Before ResizeObserver reports in browsers (or in jsdom where clientWidth === 0), derive fallback from viewport
  const effectiveWidth =
    measuredWidth > 0
      ? measuredWidth
      : typeof window !== 'undefined'
        ? Math.max(360, window.innerWidth - 260)
        : 1120;

  const canDockRail = effectiveWidth >= DOCK_THRESHOLD_PX;
  const maxAllowedRail = Math.min(360, Math.round(effectiveWidth * 0.3));
  const computedRailWidth = Math.max(272, Math.min(railWidth, maxAllowedRail));

  const showRail = !railCollapsed;

  return (
    <div ref={containerRef} className="w-full min-w-0">
      {canDockRail ? (
        <div
          className="grid items-start gap-6 lg:gap-8"
          style={{
            gridTemplateColumns: showRail ? `minmax(0, 1fr) auto` : `minmax(0, 1fr)`,
          }}
        >
          <div className="min-w-0 w-full">{primary}</div>

          <AnimatePresence initial={false}>
            {showRail && (
              <motion.div
                key="docked-utility-rail"
                initial={
                  mode === 'off'
                    ? false
                    : { opacity: 0, width: 0 }
                }
                animate={{
                  opacity: 1,
                  width: computedRailWidth,
                }}
                exit={
                  mode === 'off'
                    ? { opacity: 0 }
                    : { opacity: 0, width: 0 }
                }
                transition={
                  isDraggingRail || mode === 'off'
                    ? { duration: 0 }
                    : {
                        duration: mode === 'reduced' ? MOTION_DURATIONS.micro : MOTION_DURATIONS.panel,
                        ease: MOTION_EASING.out,
                      }
                }
                className="overflow-hidden shrink-0"
              >
                <div style={{ width: `${computedRailWidth}px` }}>{renderRail(true)}</div>
              </motion.div>
            )}
          </AnimatePresence>
        </div>
      ) : (
        <div className="flex flex-col gap-8 min-w-0">
          <div className="min-w-0 w-full">{primary}</div>

          <AnimatePresence initial={false}>
            {showRail && (
              <motion.div
                key="stacked-utility-rail"
                initial={mode === 'off' ? false : { opacity: 0, height: 0 }}
                animate={{ opacity: 1, height: 'auto' }}
                exit={mode === 'off' ? { opacity: 0 } : { opacity: 0, height: 0 }}
                transition={{
                  duration: mode === 'off' ? 0 : MOTION_DURATIONS.base,
                  ease: MOTION_EASING.out,
                }}
                className="overflow-hidden"
              >
                {renderRail(false)}
              </motion.div>
            )}
          </AnimatePresence>
        </div>
      )}
    </div>
  );
}
