import { beforeEach, afterEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { Providers } from '@/app/Providers';
import { AppRoutes } from '@/app/Router';
import { EmptyState } from '@/components/ui/Feedback';
import { ErrorState } from '@/components/shared/ErrorState';
import { ResourceModal } from '@/features/resources/ResourceModal';
import { TasksPage } from '@/features/tasks/TasksPage';
import { DigitalLibraryPage } from '@/features/library/DigitalLibraryPage';
import { SettingsPage } from '@/features/settings/SettingsPage';
import { StorageAndDataPage } from '@/features/storage/StorageAndDataPage';
import { HomePage } from '@/features/dashboard/HomePage';
import { CommandPalette } from '@/components/layout/CommandPalette';
import { workspaceService } from '@/services/mock/mockWorkspaceService';
import { resetDbConnectionForTests } from '@/storage/db';
import { useAuthStore } from '@/stores/useAuthStore';
import { useUIStore } from '@/stores/useUIStore';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function renderWithProviders(ui: React.ReactNode, initialRoute = '/') {
  return render(
    <Providers>
      <MemoryRouter initialEntries={[initialRoute]}>{ui}</MemoryRouter>
    </Providers>,
  );
}

describe('SiriusOS Component Tests (Clean Empty Initial Workspace)', () => {
  beforeEach(async () => {
    resetDbConnectionForTests();
    useAuthStore.setState({
      unlocked: false,
      statusLoaded: false,
      isInitializing: false,
      initialized: false,
      setupAvailable: false,
      owner: null,
      currentSessionId: null,
      sessionExpiresAt: null,
      idleTimeoutSeconds: null,
      csrfToken: null,
      isVerifying: false,
      error: null,
      errorCode: null,
      retryAfterSeconds: null,
    });
    useUIStore.setState({ commandPaletteOpen: false, quickCaptureOpen: false, toasts: [] });
    await workspaceService.resetWorkspace();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('enforces backend route guard, shows invalid password error, and unlocks with a simulated auth response', async () => {
    const validPassphrase = 'aurora nebula cosmos zenith 2026!';
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url === '/api/v1/auth/status') {
        return jsonResponse({
          initialized: true,
          setup_available: false,
          authenticated: false,
          password_policy: { min_length: 15, max_length: 128 },
          owner: null,
          current_session_id: null,
          session_expires_at: null,
          session_last_seen_at: null,
          idle_timeout_seconds: null,
        });
      }
      if (url === '/api/v1/auth/csrf') {
        return jsonResponse({ csrf_token: 'preauth-csrf-1', authenticated: false });
      }
      if (url === '/api/v1/auth/unlock') {
        const parsed = JSON.parse(String(init?.body ?? '{}')) as { password?: string };
        if (parsed.password !== validPassphrase) {
          return jsonResponse(
            { detail: 'Invalid credentials or inactive workspace access.', code: 'authentication_failed' },
            401,
          );
        }
        return jsonResponse({
          authenticated: true,
          owner: {
            id: '00000000-0000-0000-0000-000000000001',
            username: 'owner',
            display_name: '',
            password_updated_at: '2026-12-06T00:00:00Z',
          },
          session_id: '00000000-0000-0000-0000-000000000002',
          expires_at: new Date(Date.now() + 3_600_000).toISOString(),
          idle_timeout_seconds: 3600,
          csrf_token: 'session-csrf-1',
        });
      }
      throw new Error(`Unexpected fetch URL in route guard test: ${url}`);
    });

    const user = userEvent.setup();
    renderWithProviders(<AppRoutes />, '/knowledge/vault');

    expect(await screen.findByText('Owner Access')).toBeInTheDocument();
    expect(screen.queryByText(/sirius-demo/i)).not.toBeInTheDocument();

    const input = screen.getByLabelText('Workspace Password');
    await user.type(input, 'wrong-password-entry');
    await user.click(screen.getByRole('button', { name: /unlock workspace/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent(/invalid credentials/i);

    await user.clear(input);
    await user.type(input, validPassphrase);
    await user.click(screen.getByRole('button', { name: /unlock workspace/i }));

    expect(await screen.findByRole('heading', { name: /knowledge vault/i })).toBeInTheDocument();
    expect(await screen.findByText(/your resource library is empty/i)).toBeInTheDocument();
  });

  it('renders Home dashboard with zero counters and neutral greeting on an empty workspace', async () => {
    renderWithProviders(<HomePage />);

    expect(await screen.findByText(/Your resource library is empty/i)).toBeInTheDocument();
    expect(screen.getByText(/No tasks for today/i)).toBeInTheDocument();
    expect(screen.getByText(/0 \/ 0 completed/i)).toBeInTheDocument();
  });

  it('validates invalid URLs and saves new resources in ResourceModal', async () => {
    const user = userEvent.setup();
    const onOpenChange = vi.fn();
    renderWithProviders(<ResourceModal open={true} onOpenChange={onOpenChange} />);

    await user.type(screen.getByLabelText('Original URL'), 'javascript:alert(1)');
    await user.click(screen.getByRole('button', { name: /save resource/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent(/unsafe url scheme/i);

    await user.clear(screen.getByLabelText('Original URL'));
    await user.type(screen.getByLabelText('Original URL'), 'https://react.dev/learn');
    await user.type(screen.getByLabelText('Title'), 'React Learn Guide');
    await user.click(screen.getByRole('button', { name: /save resource/i }));

    await waitFor(() => expect(onOpenChange).toHaveBeenCalledWith(false));
  });

  it('supports quick task creation and inline completion in TasksPage', async () => {
    const user = userEvent.setup();
    renderWithProviders(<TasksPage />);

    const input = await screen.findByLabelText('Quick create task title');
    await user.type(input, 'Verify unit test coverage{enter}');

    expect(await screen.findByText('Verify unit test coverage')).toBeInTheDocument();

    const completeCb = screen.getByLabelText('Mark Verify unit test coverage done');
    await user.click(completeCb);

    await waitFor(async () => {
      const snap = await workspaceService.getSnapshot();
      const created = snap.tasks.find((t) => t.title === 'Verify unit test coverage');
      expect(created?.status).toBe('done');
    });
  });

  it('switches theme mode and persists appearance settings', async () => {
    const user = userEvent.setup();
    renderWithProviders(<SettingsPage defaultTab="appearance" />);

    const lightBtn = await screen.findByRole('button', { name: /light mode/i });
    await user.click(lightBtn);

    await waitFor(async () => {
      const prefs = await workspaceService.getPreferences();
      expect(prefs.theme).toBe('light');
    });
  });

  it('searches user-created workspace records in CommandPalette', async () => {
    const user = userEvent.setup();
    await workspaceService.createNote({
      title: 'Personal Systems Architecture',
      contentHtml: '<p>Event sourcing details</p>',
      plainText: 'Event sourcing details',
      parentId: null,
      sortOrder: 0,
      collectionId: null,
      tagIds: [],
      linkedNoteIds: [],
      linkedResourceIds: [],
      linkedProjectIds: [],
      linkedTopicIds: [],
      attachmentIds: [],
      revisions: [],
      favorite: false,
      pinned: false,
    });

    useUIStore.setState({ commandPaletteOpen: true });
    renderWithProviders(<CommandPalette />);

    const searchInput = await screen.findByLabelText('Search workspace and commands');
    await user.type(searchInput, 'Systems');

    expect(await screen.findByText(/Matching Records/i)).toBeInTheDocument();
  });

  it('handles file upload in DigitalLibraryPage', async () => {
    const user = userEvent.setup();
    const { container } = renderWithProviders(<DigitalLibraryPage />);

    await screen.findByRole('heading', { name: /digital library/i });
    const fileInput = container.querySelector('input[type="file"]') as HTMLInputElement;
    const testFile = new File(['Hello SiriusOS Markdown'], 'notes-sample.md', {
      type: 'text/markdown',
    });

    await user.upload(fileInput, testFile);

    expect(await screen.findByRole('heading', { name: 'notes-sample.md' })).toBeInTheDocument();
  });

  it('renders accessible EmptyState and ErrorState components', () => {
    const onRetry = vi.fn();
    render(
      <>
        <EmptyState title="Nothing here" description="Try adding an item." />
        <ErrorState title="Load error" message="Storage failed." onRetry={onRetry} />
      </>,
    );

    expect(screen.getByText('Nothing here')).toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent('Storage failed.');
    screen.getByRole('button', { name: /retry/i }).click();
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  it('transitions cleanly from an unloaded workspace snapshot to a loaded snapshot in StorageAndDataPage without violating Rules of Hooks', async () => {
    const user = userEvent.setup();
    const loadedSnapshot = await workspaceService.getSnapshot();
    let resolveSnapshot!: (value: typeof loadedSnapshot) => void;
    const deferredSnapshot = new Promise<typeof loadedSnapshot>((resolve) => {
      resolveSnapshot = resolve;
    });
    vi.spyOn(workspaceService, 'getSnapshot').mockReturnValueOnce(deferredSnapshot);
    const consoleErrorSpy = vi.spyOn(console, 'error');

    const { container } = renderWithProviders(<StorageAndDataPage defaultTab="backup" />);

    expect(container).toBeEmptyDOMElement();
    expect(screen.queryByRole('heading', { name: /storage & backup/i })).not.toBeInTheDocument();

    resolveSnapshot(loadedSnapshot);

    expect(await screen.findByRole('heading', { name: /storage & backup/i })).toBeInTheDocument();
    const originInput = await screen.findByLabelText(/source origin/i);
    await user.type(originInput, 'http://localhost');
    expect(originInput).toHaveValue('http://localhost');
    expect(consoleErrorSpy).not.toHaveBeenCalled();
  });
});
