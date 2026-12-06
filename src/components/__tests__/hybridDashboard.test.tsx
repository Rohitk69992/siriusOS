import { describe, it, expect, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { Providers } from '@/app/Providers';
import { HomePage } from '@/features/dashboard/HomePage';
import { workspaceService } from '@/services/mock/mockWorkspaceService';
import { resetDbConnectionForTests } from '@/storage/db';
import { useFocusStore } from '@/stores/useFocusStore';

function renderHome() {
  return render(
    <MemoryRouter>
      <Providers>
        <HomePage />
      </Providers>
    </MemoryRouter>,
  );
}

describe('Adaptive Hybrid Dashboard & Right Utility Rail', () => {
  beforeEach(async () => {
    resetDbConnectionForTests();
    await workspaceService.resetWorkspace();
    useFocusStore.getState().reset();
  });

  it('renders inline metrics and default utility rail widgets on an empty workspace without demo items', async () => {
    renderHome();

    expect(await screen.findByLabelText('Workspace statistics')).toBeInTheDocument();
    expect(screen.getByText('Pending Tasks')).toBeInTheDocument();
    expect(screen.getByText('Due Revisions')).toBeInTheDocument();

    const rail = screen.getByLabelText('Home utility rail');
    expect(rail).toBeInTheDocument();
    expect(screen.getByLabelText('Compact calendar')).toBeInTheDocument();
    expect(screen.getByLabelText('Quick scratchpad')).toBeInTheDocument();
    expect(screen.getByText(/No pinned items yet/i)).toBeInTheDocument();
    // Recent Files is optional & hidden by default
    expect(screen.queryByText(/No uploaded files yet/i)).not.toBeInTheDocument();
  });

  it('persists scratchpad text, converts to Note without clearing scratchpad, and drives shared focus timer', async () => {
    const user = userEvent.setup();
    renderHome();

    const pad = await screen.findByLabelText('Quick scratchpad');
    await user.type(pad, 'Design hybrid dashboard grid');
    await user.tab(); // blur triggers flush

    await waitFor(async () => {
      const prefs = await workspaceService.getPreferences();
      expect(prefs.quickScratchpad).toBe('Design hybrid dashboard grid');
    });

    await user.click(screen.getByRole('button', { name: /^Note$/i }));

    await waitFor(async () => {
      const snap = await workspaceService.getSnapshot();
      expect(snap.notes.some((n) => n.title.includes('Design hybrid dashboard grid'))).toBe(true);
    });
    // Scratchpad content is never automatically erased
    expect((screen.getByLabelText('Quick scratchpad') as HTMLTextAreaElement).value).toBe(
      'Design hybrid dashboard grid',
    );

    // Focus timer integrates directly with useFocusStore
    await user.click(screen.getByRole('button', { name: 'Start focus timer' }));
    expect(useFocusStore.getState().active).toBe(true);
    expect(useFocusStore.getState().paused).toBe(false);

    await user.click(screen.getByRole('button', { name: 'Pause focus timer' }));
    expect(useFocusStore.getState().paused).toBe(true);
  });

  it('supports pinning/unpinning real user items, enabling Recent Files, and collapsing the utility rail', async () => {
    const user = userEvent.setup();
    await workspaceService.createProject({
      name: 'Systems Kernel Study',
      category: 'research',
      description: '',
      objective: 'Deep study',
      status: 'active',
      progressMode: 'tasks',
      milestones: [],
      resourceIds: [],
      noteIds: [],
      attachmentIds: [],
      logs: [],
      experiments: [],
      favorite: false,
      pinned: false,
    });

    renderHome();

    const pinBtn = await screen.findByRole('button', { name: /Pin workspace item/i });
    await user.click(pinBtn);
    await user.click(await screen.findByRole('button', { name: /Systems Kernel Study/i }));

    await waitFor(async () => {
      const prefs = await workspaceService.getPreferences();
      expect(prefs.pinnedItemRefs).toHaveLength(1);
    });

    await user.click(screen.getByRole('button', { name: 'Unpin Systems Kernel Study' }));
    await waitFor(async () => {
      const prefs = await workspaceService.getPreferences();
      expect(prefs.pinnedItemRefs).toHaveLength(0);
    });

    // Enable optional Recent Files widget via Customize
    await user.click(screen.getByRole('button', { name: /Customize/i }));
    await user.click(await screen.findByRole('button', { name: 'Show Recent Files' }));
    expect(await screen.findByText(/No uploaded files yet/i)).toBeInTheDocument();

    // Collapse utility rail
    await user.click(screen.getByRole('button', { name: /Collapse utility rail/i }));
    await waitFor(async () => {
      const prefs = await workspaceService.getPreferences();
      expect(prefs.utilityRailCollapsed).toBe(true);
    });
  });
});
