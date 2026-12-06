import { lazy, Suspense, useEffect, useMemo, useState } from 'react';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import {
  Copy,
  Download,
  FilePlus2,
  FileText,
  History,
  Pin,
  Plus,
  Search,
  Star,
  Trash2,
} from 'lucide-react';
import { BacklinksPanel } from '@/components/shared/BacklinksPanel';
import { TagSelector } from '@/components/shared/TagSelector';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { Dialog } from '@/components/ui/Dialog';
import { EmptyState, Skeleton } from '@/components/ui/Feedback';
import { NativeSelect } from '@/components/ui/Input';
import {
  useWorkspaceMutation,
  useWorkspacePreferences,
  useWorkspaceSnapshot,
} from '@/hooks/useWorkspaceData';
import { workspaceService } from '@/services/mock/mockWorkspaceService';
import { useUIStore } from '@/stores/useUIStore';
import type { Note } from '@/types/domain';
import { formatTimestamp } from '@/utils/dates';
import { noteHtmlToMarkdown, triggerTextDownload } from '@/utils/export';
import type { HeadingOutlineItem } from './NoteEditor';

const LazyNoteEditor = lazy(() =>
  import('./NoteEditor').then((m) => ({ default: m.NoteEditor })),
);

export function NotesPage() {
  const { noteId } = useParams<{ noteId: string }>();
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();

  const { data: snapshot } = useWorkspaceSnapshot();
  const { data: prefs } = useWorkspacePreferences();
  const pushToast = useUIStore((s) => s.pushToast);
  const focusModeFullScreen = useUIStore((s) => s.focusModeFullScreen);
  const setFocusModeFullScreen = useUIStore((s) => s.setFocusModeFullScreen);
  const inspectItem = useUIStore((s) => s.inspectItem);
  const recordRecentOpened = useUIStore((s) => s.recordRecentOpened);

  const [search, setSearch] = useState('');
  const [outline, setOutline] = useState<HeadingOutlineItem[]>([]);
  const [historyOpen, setHistoryOpen] = useState(false);

  const createNote = useWorkspaceMutation((p: Parameters<typeof workspaceService.createNote>[0]) =>
    workspaceService.createNote(p),
  );
  const updateNote = useWorkspaceMutation(
    ({
      id,
      patch,
      recordRevision,
      revisionSummary,
    }: {
      id: string;
      patch: Partial<Note>;
      recordRevision?: boolean;
      revisionSummary?: string;
    }) => workspaceService.updateNote(id, patch, { recordRevision, revisionSummary }),
  );
  const deleteNote = useWorkspaceMutation((id: string) => workspaceService.softDeleteNote(id));
  const restoreNote = useWorkspaceMutation((id: string) =>
    workspaceService.restoreEntity('note', id),
  );

  const activeNotes = useMemo(
    () => (snapshot?.notes ?? []).filter((n) => !n.deletedAt && !n.archivedAt),
    [snapshot?.notes],
  );

  const selectedNote = useMemo(() => {
    if (noteId) return activeNotes.find((n) => n.id === noteId);
    return activeNotes[0];
  }, [activeNotes, noteId]);

  const [titleDraft, setTitleDraft] = useState('');

  useEffect(() => {
    if (selectedNote) {
      setTitleDraft(selectedNote.title);
      recordRecentOpened({
        type: 'note',
        id: selectedNote.id,
        title: selectedNote.title || 'Untitled note',
        route: `/knowledge/notes/${selectedNote.id}`,
      });
    }
  }, [selectedNote?.id]);

  useEffect(() => {
    if (searchParams.get('new') === '1') {
      searchParams.delete('new');
      setSearchParams(searchParams, { replace: true });
      void handleCreateNote(null);
    }
  }, [searchParams]);

  const handleCreateNote = async (parentId: string | null = null) => {
    const created = await createNote.mutateAsync({
      title: 'Untitled Note',
      contentHtml: '<p></p>',
      plainText: '',
      parentId,
      sortOrder: activeNotes.length,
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
    navigate(`/knowledge/notes/${created.id}`);
  };

  if (!snapshot) return null;

  const tz = prefs?.timezone ?? 'Asia/Kolkata';
  const df = prefs?.dateFormat ?? 'DD MMM YYYY';
  const collections = snapshot.collections.filter((c) => !c.deletedAt);

  const filteredTreeNotes = activeNotes.filter((n) => {
    if (!search.trim()) return true;
    const q = search.toLowerCase();
    return n.title.toLowerCase().includes(q) || n.plainText.toLowerCase().includes(q);
  });

  const renderTree = (parent: string | null, depth = 0) => {
    const children = search.trim()
      ? parent === null
        ? filteredTreeNotes
        : []
      : filteredTreeNotes.filter((n) => n.parentId === parent);
    return children.map((n) => (
      <div key={n.id}>
        <div
          className={`group flex items-center justify-between gap-1 rounded-[6px] px-2 py-1.5 text-xs transition-colors ${
            selectedNote?.id === n.id
              ? 'bg-[var(--accent-soft)] text-[var(--text-primary)] font-medium'
              : 'text-[var(--text-secondary)] hover:bg-[var(--bg-hover)]'
          }`}
          style={{ paddingLeft: `${8 + depth * 14}px` }}
        >
          <button
            type="button"
            onClick={() => navigate(`/knowledge/notes/${n.id}`)}
            className="flex items-center gap-1.5 min-w-0 flex-1 text-left cursor-pointer"
          >
            <FileText className="w-3.5 h-3.5 shrink-0 text-[var(--accent-primary)]" />
            <span className="truncate">{n.title || 'Untitled note'}</span>
          </button>
          <button
            type="button"
            title="Add subpage"
            aria-label={`Create subpage under ${n.title}`}
            onClick={() => void handleCreateNote(n.id)}
            className="opacity-0 group-hover:opacity-100 p-0.5 hover:text-[var(--accent-primary)] cursor-pointer"
          >
            <Plus className="w-3 h-3" />
          </button>
        </div>
        {!search.trim() && renderTree(n.id, depth + 1)}
      </div>
    ));
  };

  return (
    <div className="space-y-4">
      {!focusModeFullScreen && (
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-[var(--border-subtle)] pb-3">
          <div>
            <h1 className="text-[24px] font-semibold text-[var(--text-primary)] flex items-center gap-2">
              <FileText className="w-5 h-5 text-[var(--accent-primary)]" />
              Notes &amp; Documents
            </h1>
            <p className="text-xs text-[var(--text-secondary)]">
              Block editor with code syntax highlighting, KaTeX equations, nested pages, and [[wiki-links]].
            </p>
          </div>
          <Button
            size="sm"
            variant="primary"
            icon={<FilePlus2 className="w-3.5 h-3.5" />}
            onClick={() => void handleCreateNote(null)}
          >
            New Page
          </Button>
        </div>
      )}

      <div
        className={`grid gap-4 items-start ${
          focusModeFullScreen ? 'grid-cols-1 max-w-4xl mx-auto' : 'grid-cols-1 lg:grid-cols-[240px_1fr]'
        }`}
      >
        {/* Notes Hierarchy Sidebar */}
        {!focusModeFullScreen && (
          <Card padding="sm" className="space-y-3">
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-[var(--text-muted)] absolute left-2.5 top-2.5" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Filter notes…"
                aria-label="Filter notes"
                className="h-8 w-full rounded-[6px] border border-[var(--border-primary)] bg-[var(--bg-app)] pl-8 pr-2.5 text-xs text-[var(--text-primary)] focus:border-[var(--accent-primary)] focus:outline-none"
              />
            </div>

            <div className="space-y-0.5 max-h-[420px] overflow-y-auto">
              {activeNotes.length === 0 ? (
                <p className="text-xs text-[var(--text-muted)] px-1 py-2">No notes yet.</p>
              ) : (
                renderTree(null, 0)
              )}
            </div>

            {outline.length > 0 && (
              <div className="border-t border-[var(--border-subtle)] pt-2.5 space-y-1">
                <div className="text-[10.5px] font-semibold uppercase tracking-wider text-[var(--text-muted)] px-1">
                  Document Outline
                </div>
                <ul className="space-y-0.5 text-xs">
                  {outline.map((h) => (
                    <li
                      key={h.id}
                      style={{ paddingLeft: `${(h.level - 1) * 10 + 4}px` }}
                      className="text-[var(--text-secondary)] truncate py-0.5"
                    >
                      {h.text}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </Card>
        )}

        {/* Active Note Editor Workspace */}
        {!selectedNote ? (
          <EmptyState
            icon={<FileText className="w-5 h-5" />}
            title="You haven't created any notes yet."
            description="Create a note to capture technical concepts, code snippets, equations, and connected ideas."
            action={
              <Button variant="primary" size="sm" onClick={() => void handleCreateNote(null)}>
                Create note
              </Button>
            }
          />
        ) : (
          <div className="space-y-3 min-w-0">
            {/* Note Top Header & Actions */}
            <Card padding="sm" className="space-y-3">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                <input
                  type="text"
                  value={titleDraft}
                  onChange={(e) => {
                    const nextTitle = e.target.value;
                    setTitleDraft(nextTitle);
                    updateNote.mutate({ id: selectedNote.id, patch: { title: nextTitle } });
                  }}
                  aria-label="Note title"
                  placeholder="Untitled note"
                  className="text-[20px] font-semibold bg-transparent text-[var(--text-primary)] focus:outline-none flex-1 min-w-0"
                />

                <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                  <Button
                    size="xs"
                    variant="ghost"
                    icon={<Pin className={`w-3.5 h-3.5 ${selectedNote.pinned ? 'text-[var(--accent-primary)]' : ''}`} />}
                    onClick={() =>
                      updateNote.mutate({
                        id: selectedNote.id,
                        patch: { pinned: !selectedNote.pinned },
                      })
                    }
                  >
                    {selectedNote.pinned ? 'Pinned' : 'Pin'}
                  </Button>
                  <Button
                    size="xs"
                    variant="ghost"
                    icon={
                      <Star
                        className={`w-3.5 h-3.5 ${
                          selectedNote.favorite
                            ? 'fill-[var(--status-warning)] text-[var(--status-warning)]'
                            : ''
                        }`}
                      />
                    }
                    onClick={() =>
                      updateNote.mutate({
                        id: selectedNote.id,
                        patch: { favorite: !selectedNote.favorite },
                      })
                    }
                  >
                    Favorite
                  </Button>
                  <Button
                    size="xs"
                    variant="secondary"
                    icon={<History className="w-3.5 h-3.5" />}
                    onClick={() => setHistoryOpen(true)}
                  >
                    History ({selectedNote.revisions.length})
                  </Button>
                  <Button
                    size="xs"
                    variant="secondary"
                    icon={<Download className="w-3.5 h-3.5" />}
                    onClick={() =>
                      triggerTextDownload(
                        `${(selectedNote.title || 'note').replace(/[^a-z0-9_-]+/gi, '_')}.md`,
                        noteHtmlToMarkdown(selectedNote),
                        'text/markdown;charset=utf-8',
                      )
                    }
                  >
                    Export .md
                  </Button>
                  <Button
                    size="xs"
                    variant="ghost"
                    title="Duplicate note"
                    icon={<Copy className="w-3.5 h-3.5" />}
                    onClick={async () => {
                      const dup = await createNote.mutateAsync({
                        ...selectedNote,
                        title: `${selectedNote.title} (Copy)`,
                        revisions: [],
                        pinned: false,
                      });
                      navigate(`/knowledge/notes/${dup.id}`);
                    }}
                  />
                  <Button
                    size="xs"
                    variant="ghost"
                    onClick={() => inspectItem({ type: 'note', id: selectedNote.id })}
                  >
                    Inspect
                  </Button>
                  <Button
                    size="xs"
                    variant="ghost"
                    aria-label="Delete note"
                    icon={<Trash2 className="w-3.5 h-3.5 text-[var(--status-error)]" />}
                    onClick={async () => {
                      await deleteNote.mutateAsync(selectedNote.id);
                      pushToast({
                        title: 'Moved note to Trash',
                        variant: 'info',
                        actionLabel: 'Undo',
                        onAction: () => restoreNote.mutate(selectedNote.id),
                      });
                      navigate('/knowledge/notes');
                    }}
                  />
                </div>
              </div>

              {!focusModeFullScreen && (
                <div className="grid grid-cols-1 md:grid-cols-3 gap-3 pt-2 border-t border-[var(--border-subtle)] text-xs">
                  <NativeSelect
                    label="Collection"
                    value={selectedNote.collectionId ?? ''}
                    onChange={(e) =>
                      updateNote.mutate({
                        id: selectedNote.id,
                        patch: { collectionId: e.target.value || null },
                      })
                    }
                  >
                    <option value="">None</option>
                    {collections.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name}
                      </option>
                    ))}
                  </NativeSelect>

                  <NativeSelect
                    label="Parent Page"
                    value={selectedNote.parentId ?? ''}
                    onChange={(e) =>
                      updateNote.mutate({
                        id: selectedNote.id,
                        patch: { parentId: e.target.value || null },
                      })
                    }
                  >
                    <option value="">Top-level Page</option>
                    {activeNotes
                      .filter((n) => n.id !== selectedNote.id)
                      .map((n) => (
                        <option key={n.id} value={n.id}>
                          {n.title || 'Untitled note'}
                        </option>
                      ))}
                  </NativeSelect>

                  <div>
                    <span className="text-xs font-medium text-[var(--text-secondary)] block mb-1">
                      Tags
                    </span>
                    <TagSelector
                      compact
                      selectedTagIds={selectedNote.tagIds}
                      onChange={(tagIds) =>
                        updateNote.mutate({ id: selectedNote.id, patch: { tagIds } })
                      }
                    />
                  </div>
                </div>
              )}
            </Card>

            {/* Lazy-loaded Tiptap Editor */}
            <Suspense fallback={<Skeleton className="h-[460px] w-full" />}>
              <LazyNoteEditor
                note={selectedNote}
                allNotes={activeNotes}
                fullScreen={focusModeFullScreen}
                onToggleFullScreen={() => setFocusModeFullScreen(!focusModeFullScreen)}
                onOutlineChange={setOutline}
                onSaveContent={(contentHtml) =>
                  updateNote.mutate({ id: selectedNote.id, patch: { contentHtml } })
                }
                onCreateLinkedNote={async (title) =>
                  createNote.mutateAsync({
                    title,
                    contentHtml: `<p>Linked from <strong>${selectedNote.title}</strong>.</p>`,
                    plainText: '',
                    parentId: null,
                    sortOrder: activeNotes.length,
                    collectionId: selectedNote.collectionId,
                    tagIds: [],
                    linkedNoteIds: [],
                    linkedResourceIds: [],
                    linkedProjectIds: [],
                    linkedTopicIds: [],
                    attachmentIds: [],
                    revisions: [],
                    favorite: false,
                    pinned: false,
                  })
                }
                onNavigateNote={(id) => navigate(`/knowledge/notes/${id}`)}
              />
            </Suspense>

            {!focusModeFullScreen && (
              <Card>
                <BacklinksPanel entityType="note" entityId={selectedNote.id} />
              </Card>
            )}
          </div>
        )}
      </div>

      {/* Revision History Dialog */}
      {selectedNote && (
        <Dialog
          open={historyOpen}
          onOpenChange={setHistoryOpen}
          title="Local Document Revisions"
          description="Save or restore local snapshots of this note."
          maxWidth="md"
        >
          <div className="space-y-3">
            <Button
              size="sm"
              variant="primary"
              onClick={async () => {
                await updateNote.mutateAsync({
                  id: selectedNote.id,
                  patch: { contentHtml: selectedNote.contentHtml },
                  recordRevision: true,
                  revisionSummary: `Snapshot at ${new Date().toLocaleTimeString()}`,
                });
                pushToast({ title: 'Saved revision snapshot', variant: 'success' });
              }}
            >
              Save Current Snapshot
            </Button>

            {selectedNote.revisions.length === 0 ? (
              <p className="text-xs text-[var(--text-muted)]">
                No snapshots saved yet for this note.
              </p>
            ) : (
              <ul className="space-y-2">
                {selectedNote.revisions.map((rev) => (
                  <li
                    key={rev.id}
                    className="flex items-center justify-between gap-3 rounded-[6px] border border-[var(--border-primary)] bg-[var(--bg-subtle)] p-2.5 text-xs"
                  >
                    <div>
                      <div className="font-medium text-[var(--text-primary)]">{rev.summary}</div>
                      <div className="font-mono text-[11px] text-[var(--text-muted)]">
                        {formatTimestamp(rev.timestamp, tz, df)}
                      </div>
                    </div>
                    <Button
                      size="xs"
                      variant="secondary"
                      onClick={async () => {
                        await updateNote.mutateAsync({
                          id: selectedNote.id,
                          patch: { title: rev.title, contentHtml: rev.contentHtml },
                          recordRevision: true,
                          revisionSummary: `Before restoring "${rev.summary}"`,
                        });
                        setHistoryOpen(false);
                        pushToast({ title: 'Restored revision', variant: 'success' });
                      }}
                    >
                      Restore
                    </Button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </Dialog>
      )}
    </div>
  );
}
