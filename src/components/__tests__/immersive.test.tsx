import { describe, it, expect, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { Providers } from '@/app/Providers';
import { SettingsPage } from '@/features/settings/SettingsPage';
import { KnowledgeGraphPage } from '@/features/knowledge-graph/KnowledgeGraphPage';
import { workspaceService } from '@/services/mock/mockWorkspaceService';
import { resetDbConnectionForTests } from '@/storage/db';

function renderAppComponent(ui: React.ReactElement) {
  return render(
    <MemoryRouter>
      <Providers>{ui}</Providers>
    </MemoryRouter>,
  );
}

describe('Midnight Immersive settings & 2D/3D graph integration', () => {
  beforeEach(async () => {
    resetDbConnectionForTests();
    await workspaceService.resetWorkspace();
    document.documentElement.removeAttribute('data-motion');
    document.documentElement.removeAttribute('data-ambient');
    document.documentElement.removeAttribute('data-interactive3d');
    document.documentElement.removeAttribute('data-performance');
  });

  it('persists motionPreference, ambientEffects, interactive3d and performanceMode in SettingsPage', async () => {
    const user = userEvent.setup();
    renderAppComponent(<SettingsPage defaultTab="appearance" />);

    const motionOffBtn = await screen.findByRole('button', { name: 'Motion Off' });
    await user.click(motionOffBtn);

    await waitFor(async () => {
      const prefs = await workspaceService.getPreferences();
      expect(prefs.motionPreference).toBe('off');
      expect(prefs.reducedMotion).toBe(true);
      expect(document.documentElement.dataset.motion).toBe('off');
    });

    const fullMotionBtn = screen.getByRole('button', { name: 'Full Motion' });
    await user.click(fullMotionBtn);

    await waitFor(async () => {
      const prefs = await workspaceService.getPreferences();
      expect(prefs.motionPreference).toBe('full');
      expect(prefs.reducedMotion).toBe(false);
    });

    const perfSwitch = screen.getByRole('switch', { name: /performance mode/i });
    await user.click(perfSwitch);

    await waitFor(async () => {
      const prefs = await workspaceService.getPreferences();
      expect(prefs.performanceMode).toBe(true);
      expect(document.documentElement.dataset.performance).toBe('true');
      expect(document.documentElement.dataset.interactive3d).toBe('false');
    });
  });

  it('renders 2D/3D graph controls and falls back safely when WebGL or 3D is unavailable', async () => {
    const user = userEvent.setup();
    const n1 = await workspaceService.createNote({
      title: 'Attention Mechanisms',
      contentHtml: '<p>Self-attention and multi-head projection.</p>',
      plainText: 'Self-attention and multi-head projection.',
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
    await workspaceService.createNote({
      title: 'Transformer Scaling',
      contentHtml: '<p>Compute-optimal scaling laws.</p>',
      plainText: 'Compute-optimal scaling laws.',
      parentId: null,
      sortOrder: 1,
      collectionId: null,
      tagIds: [],
      linkedNoteIds: [n1.id],
      linkedResourceIds: [],
      linkedProjectIds: [],
      linkedTopicIds: [],
      attachmentIds: [],
      revisions: [],
      favorite: false,
      pinned: false,
    });

    renderAppComponent(<KnowledgeGraphPage />);

    const btn3d = await screen.findByRole('button', { name: /3d/i });
    const btn2d = screen.getByRole('button', { name: /2d/i });
    expect(btn2d).toBeInTheDocument();
    expect(btn3d).toBeInTheDocument();

    // In jsdom WebGL context is unavailable; clicking 3D should fall back cleanly without crashing
    await user.click(btn3d);
    await waitFor(() => {
      expect(
        screen.getByText(/WebGL|interactive 3D|disabled|Performance mode/i),
      ).toBeInTheDocument();
    });

    await user.click(btn2d);
    expect(await screen.findByRole('button', { name: /2d/i })).toBeInTheDocument();
  });
});
