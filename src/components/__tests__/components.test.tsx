import { beforeEach, describe, expect, it, vi } from 'vitest';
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
import { HomePage } from '@/features/dashboard/HomePage';
import { CommandPalette } from '@/components/layout/CommandPalette';
import { DEMO_ACCESS_PASSCODE } from '@/services/mock/authService';
import { workspaceService } from '@/services/mock/mockWorkspaceService';
import { resetDbConnectionForTests } from '@/storage/db';
import { useAuthStore } from '@/stores/useAuthStore';
import { useUIStore } from '@/stores/useUIStore';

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
    useAuthStore.setState({ unlocked: false, isVerifying: false, error: null });
    useUIStore.setState({ commandPaletteOpen: false, quickCaptureOpen: false, toasts: [] });
    await workspaceService.resetWorkspace();
  });

  it('enforces simulated route guard, shows invalid password error, and unlocks with demo passcode', async () => {
    const user = userEvent.setup();
    renderWithProviders(<AppRoutes />, '/knowledge/vault');

    expect(await screen.findByText('Owner Access')).toBeInTheDocument();

    const input = screen.getByLabelText('Workspace Passcode');
    await user.type(input, 'wrong-password');
    await user.click(screen.getByRole('button', { name: /unlock workspace/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent(/invalid passcode/i);

    await user.clear(input);
    await user.type(input, DEMO_ACCESS_PASSCODE);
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
});
