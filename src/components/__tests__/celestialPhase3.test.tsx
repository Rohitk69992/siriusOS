import { beforeEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { Providers } from '@/app/Providers';
import { ROUTE_REGISTRY, buildBreadcrumbs, matchRouteConfig } from '@/app/routeRegistry';
import { CommandPalette } from '@/components/layout/CommandPalette';
import { RightInspector } from '@/components/layout/RightInspector';
import { ParticleMorphCanvas } from '@/components/spatial/ParticleMorphCanvas';
import { PARTICLE_FORMATIONS, buildFormationData } from '@/components/spatial/formations';
import { SettingsPage } from '@/features/settings/SettingsPage';
import { NoteEditor } from '@/features/notes/NoteEditor';
import { createEmptySnapshot } from '@/storage/migrations';
import { resetDbConnectionForTests } from '@/storage/db';
import { workspaceService } from '@/services/mock/mockWorkspaceService';
import { useUIStore } from '@/stores/useUIStore';

function renderCelestial(ui: React.ReactElement, initialRoute = '/') {
  return render(
    <Providers>
      <MemoryRouter initialEntries={[initialRoute]}>{ui}</MemoryRouter>
    </Providers>,
  );
}

describe('SiriusOS Phase 3 — Celestial Architecture & Regressions', () => {
  beforeEach(async () => {
    resetDbConnectionForTests();
    await workspaceService.resetWorkspace();
    localStorage.clear();
    useUIStore.setState({
      inspectorOpen: false,
      inspectedItem: null,
      commandPaletteOpen: false,
      quickCaptureOpen: false,
      visualMode: 'celestial',
      contextRailWidth: 328,
      contextRailUserCollapsed: false,
      toasts: [],
    });
  });

  it('registers all core routes and resolves human-readable entity breadcrumbs instead of raw UUIDs', () => {
    expect(ROUTE_REGISTRY.length).toBeGreaterThanOrEqual(20);
    expect(matchRouteConfig('/')?.id).toBe('home');
    expect(matchRouteConfig('/inbox')?.contextCapability).toBe('inbox');
    expect(matchRouteConfig('/system/settings')?.contextCapability).toBe('none');

    const snapshot = createEmptySnapshot();
    const noteId = 'note-uuid-98765';
    snapshot.notes.push({
      id: noteId,
      title: 'Quantum Field Axioms',
      contentHtml: '<p>Lagrangian density</p>',
      plainText: 'Lagrangian density',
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
      createdAt: '2026-12-01T00:00:00Z',
      updatedAt: '2026-12-01T00:00:00Z',
    });

    const crumbs = buildBreadcrumbs(`/knowledge/notes/${noteId}`, snapshot);
    expect(crumbs.map((c) => c.label)).toEqual(['Knowledge', 'Notes', 'Quantum Field Axioms']);
    expect(crumbs.some((c) => c.label.includes(noteId))).toBe(false);
  });

  it('collapses Dynamic Context Rail cleanly when closed and supports Inbox conversion actions when open', async () => {
    const user = userEvent.setup();
    const inboxItem = await workspaceService.createInboxItem({
      kind: 'note',
      title: 'Spatial Architecture Memo',
      content: 'Use semantic elevation tiers.',
      status: 'unprocessed',
    });

    const { rerender } = renderCelestial(<RightInspector />, '/inbox');
    expect(screen.queryByRole('complementary', { name: 'Contextual inspector' })).not.toBeInTheDocument();

    act(() => useUIStore.setState({ inspectorOpen: true, inspectedItem: null }));
    rerender(
      <Providers>
        <MemoryRouter initialEntries={['/inbox']}>
          <RightInspector />
        </MemoryRouter>
      </Providers>,
    );

    const rail = await screen.findByRole('complementary', { name: 'Contextual inspector' });
    expect(rail).toBeInTheDocument();
    const handle = screen.getByRole('separator', { name: 'Resize context rail' });
    expect(handle).toHaveAttribute('tabindex', '0');
    expect(rail).toHaveClass('lg:relative');
    const prefs = await workspaceService.getPreferences();
    await waitFor(() => expect(handle).toHaveAttribute('aria-valuenow', String(prefs.utilityRailWidth)));
    handle.focus();
    await user.keyboard('{End}');
    await waitFor(() => expect(handle).toHaveAttribute('aria-valuenow', '440'));
    await user.keyboard('{ArrowRight}');
    await waitFor(() => expect(handle).toHaveAttribute('aria-valuenow', '424'));

    act(() => useUIStore.getState().inspectItem({ type: 'inbox', id: inboxItem.id }));
    expect(await screen.findByText('Spatial Architecture Memo')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Convert to Note' }));
    await waitFor(async () => {
      const snap = await workspaceService.getSnapshot();
      expect(snap.notes.some((n) => n.title === 'Spatial Architecture Memo')).toBe(true);
    });
  });

  it('switches Focus / Celestial / Immersive presentation modes from both Settings and Command Palette', async () => {
    const user = userEvent.setup();
    renderCelestial(
      <>
        <SettingsPage defaultTab="appearance" />
        <CommandPalette />
      </>,
      '/system/settings',
    );

    const focusModeBtn = await screen.findByRole('button', { name: /Focus Mode/i });
    await user.click(focusModeBtn);
    expect(useUIStore.getState().visualMode).toBe('focus');

    useUIStore.getState().setCommandPaletteOpen(true);
    const searchBox = await screen.findByRole('textbox', { name: 'Search workspace and commands' });
    await user.type(searchBox, 'Immersive');
    const immersiveOption = await screen.findByText(/Switch to Immersive Mode/i);
    await user.click(immersiveOption);

    expect(useUIStore.getState().visualMode).toBe('immersive');
    expect(useUIStore.getState().commandPaletteOpen).toBe(false);
  });

  it('generates deterministic finite geometry across all 6 Particle Morph formations and falls back cleanly without WebGL', () => {
    const count = 120;
    for (const formation of PARTICLE_FORMATIONS) {
      const first = buildFormationData(formation, count);
      const second = buildFormationData(formation, count);

      expect(first.positions.length).toBe(count * 3);
      expect(first.colors.length).toBe(count * 3);
      expect(first.seeds.length).toBe(count);
      expect(first.positions).toEqual(second.positions);

      for (let i = 0; i < first.positions.length; i++) {
        expect(Number.isFinite(first.positions[i])).toBe(true);
      }
    }

    // JSDOM has no WebGL context -> ParticleMorphCanvas falls back smoothly to 2D canvas
    const { container } = renderCelestial(
      <ParticleMorphCanvas formation="celestial_core" particleCount={180} />,
    );
    expect(container.querySelector('canvas')).not.toBeNull();
  });

  it('renders inline and block KaTeX expressions inside NoteEditor and emits heading outlines cleanly', async () => {
    const note = await workspaceService.createNote({
      title: 'Migrated mathematics',
      contentHtml: String.raw`<h1>Axioms</h1><p><strong>Unicode α <em>β</em></strong> <span data-type="inline-math" data-latex="f'(x)=\frac{d}{dx}x^2"></span></p><div data-type="block-math" data-latex="\begin{pmatrix}\alpha &amp; \beta \\ 0 &amp; 1\end{pmatrix}"></div><div data-type="block-math" data-latex="\sum_{i=1}^n i + \int_0^1 x\,dx"></div><pre><code>const value = 42;</code></pre>`,
      plainText: 'Axioms Unicode',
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

    const onOutlineChange = vi.fn();
    renderCelestial(
      <NoteEditor
        note={note}
        allNotes={[note]}
        onSaveContent={vi.fn()}
        onCreateLinkedNote={async () => note}
        onNavigateNote={vi.fn()}
        fullScreen={false}
        onToggleFullScreen={vi.fn()}
        onOutlineChange={onOutlineChange}
      />,
      `/knowledge/notes/${note.id}`,
    );

    const editorEl = await screen.findByLabelText('Note document editor');
    await waitFor(() => {
      const annotations = editorEl.querySelectorAll('.katex annotation');
      expect(annotations.length).toBe(3);
    });

    expect(editorEl.querySelectorAll('.katex-error').length).toBe(0);
    expect(onOutlineChange).toHaveBeenCalledWith(
      expect.arrayContaining([expect.objectContaining({ level: 1, text: 'Axioms' })]),
    );
  });
});
