import { useQueryClient } from '@tanstack/react-query';
import { discardRecovery, useRecoveredDrafts } from '@/services/noteDraft';
import { firstUnknown, observeOutcomes, resolveOutcome } from '@/services/workspaceApi';
import { currentConflict, observeConflicts, releaseConflict, reviewConflict } from '@/services/serverWorkspace';
import { useEffect, useRef, useState, useSyncExternalStore } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import { Outlet, useLocation } from 'react-router-dom';
import { useEffectiveMotion } from '@/hooks/useEffectiveMotion';
import { useGlobalShortcuts } from '@/hooks/useGlobalShortcuts';
import { useThemeEffect } from '@/hooks/useThemeEffect';
import { useWorkspaceSnapshot, useWorkspacePreferences } from '@/hooks/useWorkspaceData';
import { readback, serverMode, workspaceService } from '@/services/workspace';
import { useUIStore } from '@/stores/useUIStore';
import { ErrorState } from '@/components/shared/ErrorState';
import { Button } from '@/components/ui/Button';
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
    return (
      <div className="min-h-screen celestial-atmosphere flex items-center justify-center p-6">
        <ErrorState
          title="Workspace preferences unavailable."
          message="Unable to load presentation and workspace configuration from the server."
          onRetry={() => void preferences.refetch()}
        />
      </div>
    );
  }

  const hideSidebar = focusModeFullScreen || Boolean(prefs?.sidebarCollapsed);
  const transitionKey = location.pathname.startsWith('/knowledge/notes')
    ? '/knowledge/notes'
    : location.pathname.startsWith('/knowledge/vault')
      ? '/knowledge/vault'
      : location.pathname.startsWith('/execution/projects')
        ? '/execution/projects'
        : location.pathname;

  return (
    <div className="flex h-screen w-screen overflow-hidden celestial-atmosphere text-[var(--text-primary)]">
      {/* Desktop floating spatial dock */}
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
              className="fixed inset-0 bg-[var(--bg-scrim)] backdrop-blur-[3px]"
              onClick={() => setMobileDrawerOpen(false)}
              aria-hidden="true"
            />
            <motion.div
              initial={mode === 'full' ? { x: -260 } : mode === 'reduced' ? { opacity: 0 } : false}
              animate={{ x: 0, opacity: 1 }}
              exit={mode === 'full' ? { x: -260 } : { opacity: 0 }}
              transition={{ duration: mode === 'off' ? 0 : MOTION_DURATIONS.panel, ease: MOTION_EASING.out }}
              className="relative z-10 h-full"
            >
              <Sidebar mobile />
            </motion.div>
          </div>
        )}
      </AnimatePresence>

      {/* Center spatial workspace column */}
      <div className="flex flex-1 flex-col min-w-0 h-full">
        {!focusModeFullScreen && <TopBar />}

        <div className="flex flex-1 min-h-0 overflow-hidden">
          <main
            id="main-workspace"
            className="flex-1 overflow-y-auto overflow-x-hidden px-4 py-5 sm:px-6 lg:px-7 sm:py-6"
          >
            <motion.div
              key={transitionKey}
              initial={
                mode === 'full'
                  ? { opacity: 0, y: 5 }
                  : mode === 'reduced'
                    ? { opacity: 0 }
                    : false
              }
              animate={{ opacity: 1, y: 0 }}
              transition={{
                duration: mode === 'off' ? 0 : mode === 'reduced' ? MOTION_DURATIONS.micro : MOTION_DURATIONS.base,
                ease: MOTION_EASING.out,
              }}
              className="mx-auto w-full max-w-[1640px]"
            >
              {readback && (
                <p
                  role="status"
                  className="mb-4 rounded-[var(--radius-sm)] border border-[var(--accent-border)] bg-[var(--accent-soft)] px-3.5 py-2 text-xs font-medium text-[var(--accent-starlight)]"
                >
                  Migration review · Read only. Changes are disabled.
                </p>
              )}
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

function ConflictNotice({path, reset}:{path:string; reset:()=>void}) {
  const [record,setRecord] = useState<Awaited<ReturnType<typeof reviewConflict>>>();
  const [failed,setFailed] = useState(false);
  const [busy,setBusy] = useState(false);
  async function compare() {
    setBusy(true);
    try {
      if (record) {
        await releaseConflict(path,record);
        reset();
      } else setRecord(await reviewConflict(path));
    } catch {
      setRecord(undefined);
      setFailed(true);
    } finally {
      setBusy(false);
    }
  }
  return (
    <aside
      role="alert"
      className="mb-4 rounded-[var(--radius-md)] border border-[rgba(251,191,36,0.35)] bg-[var(--status-warning-soft)] p-3.5 text-xs space-y-2"
    >
      <p className="font-medium text-[var(--text-primary)]">
        A record changed on the server. Copy unsaved edits before reloading this view.
      </p>
      {record && (
        <p className="font-mono text-[11px] text-[var(--text-secondary)]">
          {record.title ?? record.name ?? 'Current record'} · version {record.version}
        </p>
      )}
      {failed && !record && (
        <p className="text-[var(--status-error)]">
          Unable to verify this version. Check the record before retrying.
        </p>
      )}
      <Button size="xs" variant="secondary" disabled={busy} onClick={() => void compare()}>
        {record ? 'Discard local edits and reload this view' : 'Compare current record'}
      </Button>
    </aside>
  );
}

function ServerOutlet() {
  const client = useQueryClient();
  const [revision,setRevision] = useState(0);
  const conflict = useSyncExternalStore(observeConflicts,currentConflict);
  const unknown = useSyncExternalStore(observeOutcomes,firstUnknown);
  const recovery = useRecoveredDrafts();
  const snapshot = useWorkspaceSnapshot();
  if (snapshot.isError && !snapshot.data) {
    return (
      <ErrorState
        title="Workspace unavailable."
        message="Unable to connect to the SiriusOS workspace backend. Verify the server is running and retry."
        onRetry={() => void snapshot.refetch()}
      />
    );
  }
  if (!snapshot.data) {
    return (
      <div role="status" aria-label="Loading workspace" className="space-y-4 py-2">
        <span className="sr-only">Loading workspace…</span>
        <div className="flex items-center gap-3">
          <div className="h-8 w-52 animate-pulse rounded-[var(--radius-sm)] bg-[var(--bg-elevated)]" />
          <div className="h-6 w-24 animate-pulse rounded-full bg-[var(--bg-elevated)]" />
        </div>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div className="h-40 md:col-span-2 animate-pulse rounded-[var(--radius-md)] bg-[var(--bg-elevated)]" />
          <div className="h-40 animate-pulse rounded-[var(--radius-md)] bg-[var(--bg-elevated)]" />
        </div>
      </div>
    );
  }
  return <>
    {snapshot.isError && (
      <p
        role="alert"
        className="mb-4 flex items-center justify-between gap-3 rounded-[var(--radius-sm)] border border-[rgba(248,113,113,0.35)] bg-[var(--status-error-soft)] px-3.5 py-2 text-xs text-[var(--text-primary)]"
      >
        <span>Could not refresh workspace snapshot.</span>
        <Button size="xs" variant="secondary" onClick={() => void snapshot.refetch()}>
          Retry
        </Button>
      </p>
    )}
    {recovery && (
      <aside
        role="alert"
        className="mb-4 rounded-[var(--radius-md)] border border-[rgba(251,191,36,0.35)] bg-[var(--status-warning-soft)] p-4 text-xs space-y-2.5"
      >
        <p className="font-medium text-[var(--text-primary)]">
          Your session expired with unsaved notes. Copy the drafts below within five minutes of expiry.
          Compare them with the server before saving. Locking or reloading clears them.
        </p>
        {[...recovery].map(([id, draft]) => (
          <details
            key={id}
            className="rounded-[var(--radius-xs)] border border-[var(--border-primary)] bg-[var(--bg-surface)] p-2.5"
          >
            <summary className="cursor-pointer font-medium text-[var(--text-primary)]">
              {draft.title || snapshot.data.notes.find((n) => n.id === id)?.title || 'Unsaved note'}
            </summary>
            <textarea
              readOnly
              aria-label="Recovered note source"
              className="mt-2 w-full rounded-[var(--radius-xs)] border border-[var(--border-subtle)] bg-[var(--bg-app)] p-2 font-mono text-xs text-[var(--text-primary)]"
              rows={6}
              value={[draft.title, draft.contentHtml].filter((x) => x !== undefined).join('\n')}
            />
          </details>
        ))}
        <Button size="xs" variant="secondary" onClick={discardRecovery}>
          Discard recovered drafts
        </Button>
      </aside>
    )}
    {unknown && (
      <aside
        role="alert"
        className="mb-4 rounded-[var(--radius-md)] border border-[rgba(248,113,113,0.35)] bg-[var(--status-error-soft)] p-3.5 text-xs flex flex-col sm:flex-row sm:items-center justify-between gap-2"
      >
        <p className="text-[var(--text-primary)]">
          The server did not confirm a change in {unknown.split('/')[0]}. Check the saved records before submitting again.
        </p>
        <Button size="xs" variant="secondary" onClick={() => resolveOutcome(unknown)}>
          I checked the server result
        </Button>
      </aside>
    )}
    {conflict && <ConflictNotice key={conflict} path={conflict} reset={() => {
      client.removeQueries({queryKey:['server']});
      void client.resetQueries({queryKey:['workspace','snapshot']});
      setRevision(n => n+1);
    }} />}
    <Outlet key={revision} />
  </>;
}
