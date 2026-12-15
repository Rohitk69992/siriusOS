import { AnimatePresence, motion } from 'motion/react';
import { ArrowDown, ArrowUp, Eye, EyeOff, RotateCcw } from 'lucide-react';
import { Button } from '@/components/ui/Button';
import { SpatialSurface } from '@/components/ui/SpatialSurface';
import { useEffectiveMotion } from '@/hooks/useEffectiveMotion';
import { useUpdatePreferences } from '@/hooks/useWorkspaceData';
import { DEFAULT_DASHBOARD_WIDGETS, DEFAULT_UTILITY_WIDGETS } from '@/storage/migrations';
import { MOTION_DURATIONS, MOTION_EASING, MOTION_SPRINGS } from '@/styles/motion';
import type { DashboardWidgetConfig, UtilityWidgetConfig } from '@/types/settings';

export interface DashboardCustomizationProps {
  open: boolean;
  primaryWidgets: DashboardWidgetConfig[];
  utilityWidgets: UtilityWidgetConfig[];
  railCollapsed: boolean;
  onToggleRail: () => void;
}

export function DashboardCustomization({
  open,
  primaryWidgets,
  utilityWidgets,
  railCollapsed,
  onToggleRail,
}: DashboardCustomizationProps) {
  const { mode } = useEffectiveMotion();
  const updatePrefs = useUpdatePreferences();

  const configurablePrimary = primaryWidgets.filter((w) => w.id !== 'upcoming_schedule');

  const movePrimary = (index: number, delta: -1 | 1) => {
    const target = index + delta;
    if (target < 0 || target >= configurablePrimary.length) return;
    const copy = [...configurablePrimary];
    const [moved] = copy.splice(index, 1);
    copy.splice(target, 0, moved);
    updatePrefs.mutate({
      dashboardWidgets: copy.map((w, idx) => ({ ...w, order: idx })),
    });
  };

  const togglePrimary = (id: DashboardWidgetConfig['id']) => {
    const next = configurablePrimary.map((w) =>
      w.id === id ? { ...w, visible: !w.visible } : w,
    );
    updatePrefs.mutate({ dashboardWidgets: next });
  };

  const moveUtility = (index: number, delta: -1 | 1) => {
    const target = index + delta;
    if (target < 0 || target >= utilityWidgets.length) return;
    const copy = [...utilityWidgets];
    const [moved] = copy.splice(index, 1);
    copy.splice(target, 0, moved);
    updatePrefs.mutate({
      utilityRailWidgets: copy.map((w, idx) => ({ ...w, order: idx })),
    });
  };

  const toggleUtility = (id: UtilityWidgetConfig['id']) => {
    const next = utilityWidgets.map((w) => (w.id === id ? { ...w, visible: !w.visible } : w));
    updatePrefs.mutate({ utilityRailWidgets: next });
  };

  return (
    <AnimatePresence initial={false}>
      {open && (
        <motion.div
          initial={mode === 'off' ? false : { opacity: 0, height: 0 }}
          animate={{ opacity: 1, height: 'auto' }}
          exit={mode === 'off' ? { opacity: 0 } : { opacity: 0, height: 0 }}
          transition={{
            duration: mode === 'off' ? 0 : MOTION_DURATIONS.base,
            ease: MOTION_EASING.out,
          }}
          className="overflow-hidden"
        >
          <SpatialSurface level="panel" className="p-4">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
              {/* Primary Workspace Sections */}
              <div className="space-y-2.5">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-[var(--text-primary)]">
                    Primary Workspace Sections
                  </span>
                  <Button
                    size="xs"
                    variant="ghost"
                    icon={<RotateCcw className="w-3 h-3" />}
                    onClick={() =>
                      updatePrefs.mutate({
                        dashboardWidgets: DEFAULT_DASHBOARD_WIDGETS.map((w) => ({ ...w })),
                      })
                    }
                  >
                    Reset
                  </Button>
                </div>
                <div className="divide-y divide-[var(--border-subtle)]">
                  {configurablePrimary.map((w, idx) => (
                    <motion.div
                      key={w.id}
                      layout
                      transition={MOTION_SPRINGS.crisp}
                      className="flex items-center justify-between py-1.5 text-xs"
                    >
                      <span className="text-[var(--text-primary)]">{w.title}</span>
                      <div className="flex items-center gap-1">
                        <button
                          type="button"
                          aria-label={`Move ${w.title} up`}
                          disabled={idx === 0}
                          onClick={() => movePrimary(idx, -1)}
                          className="p-1 rounded hover:bg-[var(--bg-hover)] disabled:opacity-30 cursor-pointer"
                        >
                          <ArrowUp className="w-3.5 h-3.5" />
                        </button>
                        <button
                          type="button"
                          aria-label={`Move ${w.title} down`}
                          disabled={idx === configurablePrimary.length - 1}
                          onClick={() => movePrimary(idx, 1)}
                          className="p-1 rounded hover:bg-[var(--bg-hover)] disabled:opacity-30 cursor-pointer"
                        >
                          <ArrowDown className="w-3.5 h-3.5" />
                        </button>
                        <button
                          type="button"
                          aria-label={w.visible ? `Hide ${w.title}` : `Show ${w.title}`}
                          onClick={() => togglePrimary(w.id)}
                          className="p-1 rounded hover:bg-[var(--bg-hover)] text-[var(--accent-primary)] cursor-pointer"
                        >
                          {w.visible ? (
                            <Eye className="w-3.5 h-3.5" />
                          ) : (
                            <EyeOff className="w-3.5 h-3.5" />
                          )}
                        </button>
                      </div>
                    </motion.div>
                  ))}
                </div>
              </div>

              {/* Right Utility Rail Widgets */}
              <div className="space-y-2.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-[var(--text-primary)]">
                    Right Utility Rail
                  </span>
                  <div className="flex items-center gap-1">
                    <Button size="xs" variant="ghost" onClick={onToggleRail}>
                      {railCollapsed ? 'Expand Rail' : 'Collapse Rail'}
                    </Button>
                    <Button
                      size="xs"
                      variant="ghost"
                      icon={<RotateCcw className="w-3 h-3" />}
                      onClick={() =>
                        updatePrefs.mutate({
                          utilityRailWidgets: DEFAULT_UTILITY_WIDGETS.map((w) => ({ ...w })),
                          utilityRailCollapsed: false,
                          utilityRailWidth: 312,
                        })
                      }
                    >
                      Reset
                    </Button>
                  </div>
                </div>
                <div className="divide-y divide-[var(--border-subtle)]">
                  {utilityWidgets.map((w, idx) => (
                    <motion.div
                      key={w.id}
                      layout
                      transition={MOTION_SPRINGS.crisp}
                      className="flex items-center justify-between py-1.5 text-xs"
                    >
                      <span className="text-[var(--text-primary)]">{w.title}</span>
                      <div className="flex items-center gap-1">
                        <button
                          type="button"
                          aria-label={`Move ${w.title} up`}
                          disabled={idx === 0}
                          onClick={() => moveUtility(idx, -1)}
                          className="p-1 rounded hover:bg-[var(--bg-hover)] disabled:opacity-30 cursor-pointer"
                        >
                          <ArrowUp className="w-3.5 h-3.5" />
                        </button>
                        <button
                          type="button"
                          aria-label={`Move ${w.title} down`}
                          disabled={idx === utilityWidgets.length - 1}
                          onClick={() => moveUtility(idx, 1)}
                          className="p-1 rounded hover:bg-[var(--bg-hover)] disabled:opacity-30 cursor-pointer"
                        >
                          <ArrowDown className="w-3.5 h-3.5" />
                        </button>
                        <button
                          type="button"
                          aria-label={w.visible ? `Hide ${w.title}` : `Show ${w.title}`}
                          onClick={() => toggleUtility(w.id)}
                          className="p-1 rounded hover:bg-[var(--bg-hover)] text-[var(--accent-primary)] cursor-pointer"
                        >
                          {w.visible ? (
                            <Eye className="w-3.5 h-3.5" />
                          ) : (
                            <EyeOff className="w-3.5 h-3.5" />
                          )}
                        </button>
                      </div>
                    </motion.div>
                  ))}
                </div>
              </div>
            </div>
          </SpatialSurface>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
