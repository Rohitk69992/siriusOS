import { useMemo, useState } from 'react';
import { Skeleton } from '@/components/ui/Feedback';
import {
  useUpdatePreferences,
  useWorkspacePreferences,
  useWorkspaceSnapshot,
} from '@/hooks/useWorkspaceData';
import { DEFAULT_DASHBOARD_WIDGETS, DEFAULT_UTILITY_WIDGETS } from '@/storage/migrations';
import { getTodayDateKey } from '@/utils/dates';
import { AdaptiveDashboardLayout } from './components/AdaptiveDashboardLayout';
import { DashboardCustomization } from './components/DashboardCustomization';
import { PrimaryWorkspace } from './components/PrimaryWorkspace';
import { UtilityRail } from './components/UtilityRail';

export function HomePage() {
  const { data: snapshot, isLoading } = useWorkspaceSnapshot();
  const { data: prefs } = useWorkspacePreferences();
  const updatePrefs = useUpdatePreferences();

  const tz = prefs?.timezone ?? 'Asia/Kolkata';
  const todayKey = getTodayDateKey(tz);

  const [customizing, setCustomizing] = useState(false);
  const [selectedDate, setSelectedDate] = useState(todayKey);
  const [dragRailWidth, setDragRailWidth] = useState<number | null>(null);

  const primaryWidgets = useMemo(() => {
    const list = prefs?.dashboardWidgets ?? DEFAULT_DASHBOARD_WIDGETS;
    return [...list].sort((a, b) => a.order - b.order);
  }, [prefs?.dashboardWidgets]);

  const utilityWidgets = useMemo(() => {
    const list = prefs?.utilityRailWidgets ?? DEFAULT_UTILITY_WIDGETS;
    return [...list].sort((a, b) => a.order - b.order);
  }, [prefs?.utilityRailWidgets]);

  const railCollapsed = Boolean(prefs?.utilityRailCollapsed);
  const persistedRailWidth = prefs?.utilityRailWidth ?? 312;
  const railWidth = dragRailWidth ?? persistedRailWidth;

  const toggleRail = () => {
    updatePrefs.mutate({ utilityRailCollapsed: !railCollapsed });
  };

  const handleResizeStart = (e: React.MouseEvent) => {
    e.preventDefault();
    const startX = e.clientX;
    const initialW = railWidth;
    let latestW = initialW;

    const onMove = (ev: MouseEvent) => {
      // Moving pointer left expands the right rail; moving right shrinks it
      latestW = Math.max(272, Math.min(380, initialW + (startX - ev.clientX)));
      setDragRailWidth(latestW);
    };
    const onUp = () => {
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('mouseup', onUp);
      setDragRailWidth(null);
      updatePrefs.mutate({ utilityRailWidth: latestW });
    };
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onUp);
  };

  if (isLoading || !snapshot) {
    return (
      <div className="space-y-6 w-full">
        <Skeleton className="h-12 w-72" />
        <Skeleton className="h-40 w-full" />
        <Skeleton className="h-40 w-full" />
      </div>
    );
  }

  return (
    <AdaptiveDashboardLayout
      railCollapsed={railCollapsed}
      railWidth={railWidth}
      isDraggingRail={dragRailWidth !== null}
      primary={
        <PrimaryWorkspace
          snapshot={snapshot}
          prefs={prefs}
          todayKey={todayKey}
          widgets={primaryWidgets}
          customizing={customizing}
          setCustomizing={setCustomizing}
          railCollapsed={railCollapsed}
          onToggleRail={toggleRail}
          customizationSlot={
            <DashboardCustomization
              open={customizing}
              primaryWidgets={primaryWidgets}
              utilityWidgets={utilityWidgets}
              railCollapsed={railCollapsed}
              onToggleRail={toggleRail}
            />
          }
        />
      }
      renderRail={(docked) => (
        <UtilityRail
          snapshot={snapshot}
          prefs={prefs}
          todayKey={todayKey}
          selectedDate={selectedDate}
          onSelectDate={setSelectedDate}
          widgets={utilityWidgets}
          docked={docked}
          onCollapseRail={toggleRail}
          onResizeStart={handleResizeStart}
        />
      )}
    />
  );
}
