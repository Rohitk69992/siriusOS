import { skipToken, useQuery, useQueryClient } from '@tanstack/react-query';
import { discardRecovery, useRecoveredDrafts } from '@/services/noteDraft';
import type { TrackOutline } from '@/services/serverWorkspace';
import { useEffect, useRef } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import { Outlet, useLocation } from 'react-router-dom';
import { useEffectiveMotion } from '@/hooks/useEffectiveMotion';
import { useGlobalShortcuts } from '@/hooks/useGlobalShortcuts';
import { useThemeEffect } from '@/hooks/useThemeEffect';
import { useWorkspaceSnapshot, useWorkspacePreferences } from '@/hooks/useWorkspaceData';
import { readback, serverMode, workspaceService } from '@/services/workspace';
import { useUIStore } from '@/stores/useUIStore';
import { MOTION_DURATIONS, MOTION_EASING } from '@/styles/motion';
import { ToastViewport } from '@/components/ui/Feedback';
import { CommandPalette } from './CommandPalette';
import { QuickCaptureModal } from './QuickCaptureModal';
import { RightInspector } from './RightInspector';
import { Sidebar } from './Sidebar';
import { TopBar } from './TopBar';

export function AppShell() {
  useThemeEffect();
  useGlobalShortcuts(true);

  const location = useLocation();
  const { mode } = useEffectiveMotion();
  const preferences = useWorkspacePreferences();
  const prefs = preferences.data;
  const mobileDrawerOpen = useUIStore((s) => s.mobileDrawerOpen);
  const setMobileDrawerOpen = useUIStore((s) => s.setMobileDrawerOpen);
  const focusModeFullScreen = useUIStore((s) => s.focusModeFullScreen);

  // Deterministic recurring-task evaluation on workspace startup/refresh
  const client = useQueryClient();
  const evaluated = useRef(false);
  useEffect(() => {
    if (readback || evaluated.current || (serverMode && !prefs)) return;
    evaluated.current = true;
    void workspaceService.runRecurrenceCheck().then(tasks => {
      if (serverMode && tasks.length) void client.invalidateQueries({queryKey:['workspace','snapshot']});
    }).catch(() => {
      if (serverMode) useUIStore.getState().pushToast({title:'Recurring task check failed',variant:'error'});
    });
  }, [client,prefs]);

  if (serverMode && preferences.isError) {
    return <div role="alert">Workspace preferences unavailable. <button onClick={() => void preferences.refetch()}>Retry</button></div>;
  }

  const hideSidebar = focusModeFullScreen || Boolean(prefs?.sidebarCollapsed);
  const isHomeRoute = location.pathname === '/';

  return (
    <div className="flex h-screen w-screen overflow-hidden bg-[var(--bg-app)] text-[var(--text-primary)]">
      {/* Desktop persistent sidebar */}
      {!hideSidebar && (
        <div className="hidden md:block shrink-0 h-full no-print">
          <Sidebar />
        </div>
      )}

      {/* Mobile slide-over navigation drawer */}
      <AnimatePresence initial={false}>
        {mobileDrawerOpen && (
          <div className="fixed inset-0 z-50 flex md:hidden">
            <motion.div
              initial={mode === 'off' ? false : { opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              transition={{ duration: mode === 'off' ? 0 : MOTION_DURATIONS.base }}
              className="fixed inset-0 bg-black/60"
              onClick={() => setMobileDrawerOpen(false)}
              aria-hidden="true"
            />
            <motion.div
              initial={mode === 'full' ? { x: -252 } : mode === 'reduced' ? { opacity: 0 } : false}
              animate={{ x: 0, opacity: 1 }}
              exit={mode === 'full' ? { x: -252 } : { opacity: 0 }}
              transition={{ duration: mode === 'off' ? 0 : MOTION_DURATIONS.panel, ease: MOTION_EASING.out }}
              className="relative z-10 h-full"
            >
              <Sidebar mobile />
            </motion.div>
          </div>
        )}
      </AnimatePresence>

      {/* Center workspace column */}
      <div className="flex flex-1 flex-col min-w-0 h-full">
        {!focusModeFullScreen && <TopBar />}

        <div className="flex flex-1 min-h-0 overflow-hidden">
          <main
            id="main-workspace"
            className={`flex-1 overflow-y-auto overflow-x-hidden ${
              isHomeRoute ? 'px-4 py-5 sm:px-6 lg:px-7 sm:py-6' : 'px-4 py-5 sm:px-8 sm:py-7'
            }`}
          >
            <motion.div
              key={location.pathname}
              initial={
                mode === 'full'
                  ? { opacity: 0, y: 4 }
                  : mode === 'reduced'
                    ? { opacity: 0 }
                    : false
              }
              animate={{ opacity: 1, y: 0 }}
              transition={{
                duration: mode === 'off' ? 0 : mode === 'reduced' ? MOTION_DURATIONS.micro : MOTION_DURATIONS.base,
                ease: MOTION_EASING.out,
              }}
              className={isHomeRoute ? 'w-full' : 'mx-auto w-full max-w-[1280px]'}
            >
              {readback && <p role="status">Migration review · Read only. Changes are disabled.</p>}
              {serverMode ? <ServerOutlet /> : <Outlet />}
            </motion.div>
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

function ServerOutlet() {
  const recovery = useRecoveredDrafts();
  const location = useLocation();
  const { data: tracks } = useQuery<TrackOutline[]>({queryKey:['trackOutline'], queryFn:skipToken});
  const snapshot = useWorkspaceSnapshot();
  if (snapshot.isError && !snapshot.data) return (
    <div role="alert">Workspace unavailable. <button onClick={() => void snapshot.refetch()}>Retry</button></div>
  );
  if (!snapshot.data) return <div role="status">
    {location.pathname.endsWith('/learning') && tracks?.filter(t=>!t.archivedAt).map(track =>
      <p key={track.id}>{track.name} · {track.completedTopics} / {track.totalTopics} topics complete</p>)}
    Loading workspace…
  </div>;
  return <>
    {snapshot.isError && <p role="alert">Could not refresh. <button onClick={() => void snapshot.refetch()}>Retry</button></p>}
    {recovery && <aside role="alert" className="p-4 border rounded">
      <p>Your session expired with unsaved notes. Copy the drafts below within five minutes of expiry.
        Compare them with the server before saving. Locking or reloading clears them.</p>
      {[...recovery].map(([id,draft])=><details key={id}>
        <summary>{draft.title || snapshot.data.notes.find(n=>n.id===id)?.title || 'Unsaved note'}</summary>
        <textarea readOnly aria-label="Recovered note source" className="w-full" rows={6}
          value={[draft.title,draft.contentHtml].filter(x=>x!==undefined).join('\n')} />
      </details>)}
      <button onClick={discardRecovery}>Discard recovered drafts</button>
    </aside>}
    <Outlet />
  </>;
}
