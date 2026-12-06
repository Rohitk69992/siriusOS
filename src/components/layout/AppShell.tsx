import { useEffect } from 'react';
import { Outlet } from 'react-router-dom';
import { useGlobalShortcuts } from '@/hooks/useGlobalShortcuts';
import { useThemeEffect } from '@/hooks/useThemeEffect';
import { useWorkspacePreferences } from '@/hooks/useWorkspaceData';
import { workspaceService } from '@/services/mock/mockWorkspaceService';
import { useUIStore } from '@/stores/useUIStore';
import { ToastViewport } from '@/components/ui/Feedback';
import { CommandPalette } from './CommandPalette';
import { QuickCaptureModal } from './QuickCaptureModal';
import { RightInspector } from './RightInspector';
import { Sidebar } from './Sidebar';
import { TopBar } from './TopBar';

export function AppShell() {
  useThemeEffect();
  useGlobalShortcuts(true);

  const { data: prefs } = useWorkspacePreferences();
  const mobileDrawerOpen = useUIStore((s) => s.mobileDrawerOpen);
  const setMobileDrawerOpen = useUIStore((s) => s.setMobileDrawerOpen);
  const focusModeFullScreen = useUIStore((s) => s.focusModeFullScreen);

  // Deterministic recurring-task evaluation on workspace startup/refresh
  useEffect(() => {
    void workspaceService.runRecurrenceCheck().catch(() => undefined);
  }, []);

  const hideSidebar = focusModeFullScreen || Boolean(prefs?.sidebarCollapsed);

  return (
    <div className="flex h-screen w-screen overflow-hidden bg-[var(--bg-app)] text-[var(--text-primary)]">
      {/* Desktop persistent sidebar */}
      {!hideSidebar && (
        <div className="hidden md:block shrink-0 h-full no-print">
          <Sidebar />
        </div>
      )}

      {/* Mobile slide-over navigation drawer */}
      {mobileDrawerOpen && (
        <div className="fixed inset-0 z-50 flex md:hidden">
          <div
            className="fixed inset-0 bg-black/60"
            onClick={() => setMobileDrawerOpen(false)}
            aria-hidden="true"
          />
          <div className="relative z-10 h-full">
            <Sidebar mobile />
          </div>
        </div>
      )}

      {/* Center workspace column */}
      <div className="flex flex-1 flex-col min-w-0 h-full">
        {!focusModeFullScreen && <TopBar />}

        <div className="flex flex-1 min-h-0 overflow-hidden">
          <main
            id="main-workspace"
            className="flex-1 overflow-y-auto overflow-x-hidden px-4 py-5 sm:px-8 sm:py-7"
          >
            <div className="mx-auto w-full max-w-[1160px]">
              <Outlet />
            </div>
          </main>

          {!focusModeFullScreen && <RightInspector />}
        </div>
      </div>

      <CommandPalette />
      <QuickCaptureModal />
      <ToastViewport />
    </div>
  );
}
