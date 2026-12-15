import { lazy, Suspense, useEffect } from 'react';
import { BrowserRouter, Link, Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { AppShell } from '@/components/layout/AppShell';
import { Skeleton } from '@/components/ui/Feedback';
import { MinimalEmptyState } from '@/components/ui/WorkspacePrimitives';
import { LoginPage } from '@/features/auth/LoginPage';
import { subscribeAuthBroadcast, useAuthStore } from '@/stores/useAuthStore';
import { ErrorBoundary } from './ErrorBoundary';

const HomePage = lazy(() =>
  import('@/features/dashboard/HomePage').then((m) => ({ default: m.HomePage })),
);
const TodayPage = lazy(() =>
  import('@/features/dashboard/TodayPage').then((m) => ({ default: m.TodayPage })),
);
const FavoritesPage = lazy(() =>
  import('@/features/dashboard/FavoritesPage').then((m) => ({ default: m.FavoritesPage })),
);
const RecentActivityPage = lazy(() =>
  import('@/features/dashboard/RecentActivityPage').then((m) => ({
    default: m.RecentActivityPage,
  })),
);
const InboxPage = lazy(() =>
  import('@/features/inbox/InboxPage').then((m) => ({ default: m.InboxPage })),
);
const KnowledgeVaultPage = lazy(() =>
  import('@/features/resources/KnowledgeVaultPage').then((m) => ({
    default: m.KnowledgeVaultPage,
  })),
);
const ResourceDetailPage = lazy(() =>
  import('@/features/resources/ResourceDetailPage').then((m) => ({
    default: m.ResourceDetailPage,
  })),
);
const NotesPage = lazy(() =>
  import('@/features/notes/NotesPage').then((m) => ({ default: m.NotesPage })),
);
const DigitalLibraryPage = lazy(() =>
  import('@/features/library/DigitalLibraryPage').then((m) => ({
    default: m.DigitalLibraryPage,
  })),
);
const KnowledgeGraphPage = lazy(() =>
  import('@/features/knowledge-graph/KnowledgeGraphPage').then((m) => ({
    default: m.KnowledgeGraphPage,
  })),
);
const DatabasesPage = lazy(() =>
  import('@/features/databases/DatabasesPage').then((m) => ({ default: m.DatabasesPage })),
);
const TasksPage = lazy(() =>
  import('@/features/tasks/TasksPage').then((m) => ({ default: m.TasksPage })),
);
const ProjectsPage = lazy(() =>
  import('@/features/projects/ProjectsPage').then((m) => ({ default: m.ProjectsPage })),
);
const ProjectWorkspacePage = lazy(() =>
  import('@/features/projects/ProjectWorkspacePage').then((m) => ({
    default: m.ProjectWorkspacePage,
  })),
);
const CalendarPage = lazy(() =>
  import('@/features/calendar/CalendarPage').then((m) => ({ default: m.CalendarPage })),
);
const FocusPage = lazy(() =>
  import('@/features/focus/FocusPage').then((m) => ({ default: m.FocusPage })),
);
const LearningOSPage = lazy(() =>
  import('@/features/learning/LearningOSPage').then((m) => ({ default: m.LearningOSPage })),
);
const RevisionCentrePage = lazy(() =>
  import('@/features/revision/RevisionCentrePage').then((m) => ({
    default: m.RevisionCentrePage,
  })),
);
const SkillsPage = lazy(() =>
  import('@/features/revision/SkillsPage').then((m) => ({ default: m.SkillsPage })),
);
const GoalsPage = lazy(() =>
  import('@/features/goals/GoalsPage').then((m) => ({ default: m.GoalsPage })),
);
const AnalyticsPage = lazy(() =>
  import('@/features/analytics/AnalyticsPage').then((m) => ({ default: m.AnalyticsPage })),
);
const ReviewPage = lazy(() =>
  import('@/features/analytics/ReviewPage').then((m) => ({ default: m.ReviewPage })),
);
const SettingsPage = lazy(() =>
  import('@/features/settings/SettingsPage').then((m) => ({ default: m.SettingsPage })),
);
const StorageAndDataPage = lazy(() =>
  import('@/features/storage/StorageAndDataPage').then((m) => ({
    default: m.StorageAndDataPage,
  })),
);
const TrashPage = lazy(() =>
  import('@/features/trash/TrashPage').then((m) => ({ default: m.TrashPage })),
);

function RouteLoadingFallback() {
  return (
    <div className="space-y-4 p-2">
      <div className="flex items-center gap-3">
        <Skeleton className="h-9 w-56 rounded-[var(--radius-md)]" />
        <Skeleton className="h-7 w-24 rounded-full" />
      </div>
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <Skeleton className="h-44 md:col-span-2 rounded-[var(--radius-md)]" />
        <Skeleton className="h-44 rounded-[var(--radius-md)]" />
      </div>
    </div>
  );
}

function AuthGateLoading() {
  return (
    <div className="min-h-screen flex flex-col items-center justify-center celestial-atmosphere text-[var(--text-primary)] px-6">
      <div className="celestial-surface-panel rounded-[var(--radius-lg)] px-6 py-5 flex flex-col items-center gap-3 text-center">
        <Skeleton className="h-10 w-10 rounded-[var(--radius-md)]" />
        <p className="text-xs font-medium text-[var(--text-secondary)]">
          Verifying SiriusOS workspace authority…
        </p>
      </div>
    </div>
  );
}

function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const unlocked = useAuthStore((s) => s.unlocked);
  const statusLoaded = useAuthStore((s) => s.statusLoaded);
  const location = useLocation();
  if (!statusLoaded) {
    return <AuthGateLoading />;
  }
  if (!unlocked) {
    return <Navigate to="/login" state={{ from: location }} replace />;
  }
  return <>{children}</>;
}

function PublicOnlyLogin() {
  const unlocked = useAuthStore((s) => s.unlocked);
  const statusLoaded = useAuthStore((s) => s.statusLoaded);
  if (!statusLoaded) {
    return <AuthGateLoading />;
  }
  if (unlocked) {
    return <Navigate to="/" replace />;
  }
  return <LoginPage />;
}

function NotFoundPage() {
  return (
    <MinimalEmptyState
      title="Page not found"
      description="The requested SiriusOS route does not exist."
      action={
        <Link to="/" className="text-xs font-medium text-[var(--accent-primary)] hover:underline">
          Return to Command Centre →
        </Link>
      }
      className="py-20"
    />
  );
}

export function AppRoutes() {
  const statusLoaded = useAuthStore((s) => s.statusLoaded);
  const unlocked = useAuthStore((s) => s.unlocked);
  const sessionExpiresAt = useAuthStore((s) => s.sessionExpiresAt);
  const initializeAuth = useAuthStore((s) => s.initializeAuth);
  const handleSessionExpired = useAuthStore((s) => s.handleSessionExpired);
  const applyExternalLock = useAuthStore((s) => s.applyExternalLock);

  useEffect(() => {
    if (!statusLoaded) {
      void initializeAuth();
    }
  }, [statusLoaded, initializeAuth]);

  useEffect(() => {
    return subscribeAuthBroadcast((ev) => {
      if (ev.type === 'locked') {
        applyExternalLock(ev.reason, ev.message);
      } else if (ev.type === 'unlocked') {
        const state = useAuthStore.getState();
        if (!state.unlocked && !state.logoutRevocationPending) {
          void initializeAuth(true);
        }
      }
    });
  }, [applyExternalLock, initializeAuth]);

  useEffect(() => {
    if (!unlocked) return;
    const handleVisibility = () => {
      if (document.visibilityState === 'visible') {
        void initializeAuth(true);
      }
    };
    document.addEventListener('visibilitychange', handleVisibility);
    return () => document.removeEventListener('visibilitychange', handleVisibility);
  }, [unlocked, initializeAuth]);

  useEffect(() => {
    if (!unlocked || !sessionExpiresAt) return;
    const expiresMs = Date.parse(sessionExpiresAt);
    if (!Number.isFinite(expiresMs)) return;
    const remainingMs = expiresMs - Date.now();
    if (remainingMs <= 0) {
      handleSessionExpired('Your authentication session expired. Unlock SiriusOS again.');
      return;
    }
    const timer = window.setTimeout(() => {
      void initializeAuth(true);
    }, Math.min(remainingMs + 250, 2_147_483_647));
    return () => window.clearTimeout(timer);
  }, [unlocked, sessionExpiresAt, handleSessionExpired, initializeAuth]);

  return (
    <ErrorBoundary>
      <Suspense fallback={<RouteLoadingFallback />}>
        <Routes>
          <Route path="/login" element={<PublicOnlyLogin />} />

          <Route
            path="/"
            element={
              <ProtectedRoute>
                <AppShell />
              </ProtectedRoute>
            }
          >
            <Route index element={<HomePage />} />
            <Route path="inbox" element={<InboxPage />} />
            <Route path="today" element={<TodayPage />} />
            <Route path="favorites" element={<FavoritesPage />} />
            <Route path="activity" element={<RecentActivityPage />} />

            <Route path="knowledge/vault" element={<KnowledgeVaultPage />} />
            <Route path="knowledge/vault/:resourceId" element={<ResourceDetailPage />} />
            <Route path="knowledge/notes/:noteId?" element={<NotesPage />} />
            <Route path="knowledge/library" element={<DigitalLibraryPage />} />
            <Route path="knowledge/graph" element={<KnowledgeGraphPage />} />
            <Route path="knowledge/databases" element={<DatabasesPage />} />

            <Route path="execution/tasks" element={<TasksPage />} />
            <Route path="execution/projects" element={<ProjectsPage />} />
            <Route path="execution/projects/:projectId" element={<ProjectWorkspacePage />} />
            <Route path="execution/calendar" element={<CalendarPage />} />
            <Route path="execution/focus" element={<FocusPage />} />

            <Route path="learning" element={<LearningOSPage />} />
            <Route path="learning/revision" element={<RevisionCentrePage />} />
            <Route path="learning/skills" element={<SkillsPage />} />
            <Route path="learning/goals" element={<GoalsPage />} />

            <Route path="insights/analytics" element={<AnalyticsPage />} />
            <Route path="insights/review/weekly" element={<ReviewPage period="weekly" />} />
            <Route path="insights/review/monthly" element={<ReviewPage period="monthly" />} />

            <Route path="system/settings" element={<SettingsPage />} />
            <Route
              path="system/settings/appearance"
              element={<SettingsPage defaultTab="appearance" />}
            />
            <Route
              path="system/settings/preferences"
              element={<SettingsPage defaultTab="workspace" />}
            />
            <Route
              path="system/settings/shortcuts"
              element={<SettingsPage defaultTab="shortcuts" />}
            />
            <Route
              path="system/settings/security"
              element={<SettingsPage defaultTab="security" />}
            />
            <Route path="system/storage" element={<StorageAndDataPage />} />
            <Route
              path="system/import-export"
              element={<StorageAndDataPage defaultTab="import-export" />}
            />
            <Route path="system/backup" element={<StorageAndDataPage defaultTab="backup" />} />
            <Route path="system/trash" element={<TrashPage />} />

            <Route path="*" element={<NotFoundPage />} />
          </Route>
        </Routes>
      </Suspense>
    </ErrorBoundary>
  );
}

export function Router() {
  return (
    <BrowserRouter>
      <AppRoutes />
    </BrowserRouter>
  );
}
