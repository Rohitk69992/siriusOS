import { AnimatePresence, motion } from 'motion/react';
import { ChevronDown, PanelRightClose } from 'lucide-react';
import { useEffectiveMotion } from '@/hooks/useEffectiveMotion';
import { useUpdatePreferences } from '@/hooks/useWorkspaceData';
import { MOTION_DURATIONS, MOTION_EASING, MOTION_SPRINGS } from '@/styles/motion';
import type { WorkspaceSnapshot } from '@/types/domain';
import type { UtilityWidgetConfig, UtilityWidgetId, WorkspacePreferences } from '@/types/settings';
import { CompactCalendar } from './CompactCalendar';
import { FocusWidget } from './FocusWidget';
import { PinnedItemsWidget } from './PinnedItemsWidget';
import { RecentFilesWidget } from './RecentFilesWidget';
import { ScratchpadWidget } from './ScratchpadWidget';
import { UpcomingAgenda } from './UpcomingAgenda';

export interface UtilityRailProps {
  snapshot: WorkspaceSnapshot;
  prefs?: WorkspacePreferences;
  todayKey: string;
  selectedDate: string;
  onSelectDate: (dateKey: string) => void;
  widgets: UtilityWidgetConfig[];
  docked: boolean;
  onCollapseRail: () => void;
  onResizeStart?: (e: React.MouseEvent) => void;
}

export function UtilityRail({
  snapshot,
  prefs,
  todayKey,
  selectedDate,
  onSelectDate,
  widgets,
  docked,
  onCollapseRail,
  onResizeStart,
}: UtilityRailProps) {
  const { mode } = useEffectiveMotion();
  const updatePrefs = useUpdatePreferences();

  const toggleWidgetCollapsed = (id: UtilityWidgetId) => {
    const next = widgets.map((w) => (w.id === id ? { ...w, collapsed: !w.collapsed } : w));
    updatePrefs.mutate({ utilityRailWidgets: next });
  };

  const renderWidgetBody = (id: UtilityWidgetId) => {
    switch (id) {
      case 'compact_calendar':
        return (
          <CompactCalendar
            snapshot={snapshot}
            prefs={prefs}
            todayKey={todayKey}
            selectedDate={selectedDate}
            onSelectDate={onSelectDate}
          />
        );
      case 'upcoming_schedule':
        return <UpcomingAgenda snapshot={snapshot} prefs={prefs} todayKey={todayKey} />;
      case 'focus_session':
        return <FocusWidget snapshot={snapshot} prefs={prefs} todayKey={todayKey} />;
      case 'scratchpad':
        return <ScratchpadWidget prefs={prefs} />;
      case 'pinned_items':
        return <PinnedItemsWidget snapshot={snapshot} prefs={prefs} />;
      case 'recent_files':
        return <RecentFilesWidget snapshot={snapshot} />;
      default:
        return null;
    }
  };

  const visibleWidgets = widgets.filter((w) => w.visible);

  return (
    <aside
      aria-label="Home utility rail"
      className={`relative min-w-0 ${
        docked
          ? 'border-l border-[var(--border-subtle)] pl-5 lg:pl-6'
          : 'border-t border-[var(--border-subtle)] pt-6'
      }`}
    >
      {/* Subtle desktop resize handle along hairline separator */}
      {docked && onResizeStart && (
        <div
          role="separator"
          aria-orientation="vertical"
          aria-label="Resize utility rail"
          onMouseDown={onResizeStart}
          className="hidden lg:block absolute top-0 bottom-0 -left-1 w-2 cursor-col-resize hover:bg-[var(--accent-soft)] transition-colors"
        />
      )}

      {/* Rail bar header */}
      <div className="flex items-center justify-between pb-3 mb-4 border-b border-[var(--border-subtle)]">
        <span className="text-[11px] font-medium uppercase tracking-[0.07em] text-[var(--text-muted)]">
          Utility Rail
        </span>
        <button
          type="button"
          onClick={onCollapseRail}
          aria-label="Collapse utility rail"
          className="inline-flex items-center gap-1 rounded-[5px] px-1.5 py-0.5 text-[11px] text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer transition-colors"
        >
          <PanelRightClose className="w-3.5 h-3.5" />
          <span>Hide</span>
        </button>
      </div>

      {visibleWidgets.length === 0 ? (
        <p className="text-xs text-[var(--text-muted)]">
          All utility widgets are hidden. Open Customize to enable them.
        </p>
      ) : (
        <div className="space-y-5 divide-y divide-[var(--border-subtle)]">
          {visibleWidgets.map((w, idx) => {
            const isCollapsed = Boolean(w.collapsed);
            return (
              <motion.section
                key={w.id}
                layout
                transition={MOTION_SPRINGS.soft}
                className={idx > 0 ? 'pt-5' : ''}
              >
                <button
                  type="button"
                  onClick={() => toggleWidgetCollapsed(w.id)}
                  aria-expanded={!isCollapsed}
                  className="flex w-full items-center justify-between gap-2 pb-2.5 text-left cursor-pointer group"
                >
                  <span className="text-[11px] font-medium uppercase tracking-[0.06em] text-[var(--text-muted)] group-hover:text-[var(--text-secondary)] transition-colors">
                    {w.title}
                  </span>
                  <ChevronDown
                    className={`w-3.5 h-3.5 text-[var(--text-muted)] transition-transform ${
                      mode === 'off' ? 'duration-0' : 'duration-150'
                    } ${isCollapsed ? '-rotate-90' : ''}`}
                  />
                </button>

                <AnimatePresence initial={false}>
                  {!isCollapsed && (
                    <motion.div
                      initial={mode === 'off' ? false : { opacity: 0, height: 0 }}
                      animate={{ opacity: 1, height: 'auto' }}
                      exit={mode === 'off' ? { opacity: 1 } : { opacity: 0, height: 0 }}
                      transition={{
                        duration: mode === 'off' ? 0 : MOTION_DURATIONS.base,
                        ease: MOTION_EASING.out,
                      }}
                      className="overflow-hidden"
                    >
                      {renderWidgetBody(w.id)}
                    </motion.div>
                  )}
                </AnimatePresence>
              </motion.section>
            );
          })}
        </div>
      )}
    </aside>
  );
}
