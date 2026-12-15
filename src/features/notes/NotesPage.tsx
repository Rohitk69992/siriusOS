import { lazy, Suspense, useEffect, useMemo, useState } from 'react';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import {
  Copy,
  Download,
  FilePlus2,
  FileText,
  History,
  PanelLeftClose,
  PanelLeftOpen,
  Pin,
  Plus,
  Search,
  Star,
  Trash2,
} from 'lucide-react';
import { SpatialSurface } from '@/components/ui/SpatialSurface';
import { BacklinksPanel } from '@/components/shared/BacklinksPanel';
import { TagSelector } from '@/components/shared/TagSelector';
import { Button } from '@/components/ui/Button';
import { Dialog } from '@/components/ui/Dialog';
import { Skeleton } from '@/components/ui/Feedback';
import { NativeSelect } from '@/components/ui/Input';
import {
  ContextualActions,
  MinimalEmptyState,
  PageHeader,
  SectionDivider,
} from '@/components/ui/WorkspacePrimitives';
import {
  useWorkspaceMutation,
  useWorkspacePreferences,
  useWorkspaceSnapshot,
} from '@/hooks/useWorkspaceData';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { loadNote, acceptReviewedNote, bindNoteEditor } from '@/services/serverWorkspace';
import { request } from '@/services/workspaceApi';
import { discardNoteDraft, isCurrentDraft, hasStagedContent, useNoteDraft, saveDraft, stageNoteContent } from '@/services/noteDraft';
import { serverMode, workspaceService } from '@/services/workspace';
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
  const client = useQueryClient();

  const { data: snapshot, refetch } = useWorkspaceSnapshot();
  const { data: prefs } = useWorkspacePreferences();
  const pushToast = useUIStore((s) => s.pushToast);
  const focusModeFullScreen = useUIStore((s) => s.focusModeFullScreen);
  const setFocusModeFullScreen = useUIStore((s) => s.setFocusModeFullScreen);
  const inspectItem = useUIStore((s) => s.inspectItem);
  const recordRecentOpened = useUIStore((s) => s.recordRecentOpened);

  const [search, setSearch] = useState('');
  const [outline, setOutline] = useState<HeadingOutlineItem[]>([]);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [navCollapsed, setNavCollapsed] = useState(false);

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
    }) => {
      const commit = () => workspaceService.updateNote(id, patch, { recordRevision, revisionSummary });
      if (serverMode && patch.contentHtml !== undefined) return saveDraft(id,'contentHtml',patch.contentHtml,commit);
      if (serverMode && patch.title !== undefined) return saveDraft(id,'title',patch.title,commit);
      return commit();
    },
  );
  const deleteNote = useWorkspaceMutation((id: string) => workspaceService.softDeleteNote(id));
  const restoreNote = useWorkspaceMutation((id: string) =>
    workspaceService.restoreEntity('note', id),
  );

  const [offset, setOffset] = useState(0);
  const [opened, setOpened] = useState('');
  const pageSize = 40;
  const summaries = useQuery({
    queryKey:['server','note-list',search,offset], enabled:serverMode, gcTime:0, retry:false,
    queryFn:({signal}) => request<{items:Note[]; total:number}>(
      'notes?' + new URLSearchParams({search:search.trim(),limit:String(pageSize),offset:String(offset)}), {signal}),
  });
  const activeNotes = useMemo(() => serverMode ? summaries.data?.items ?? [] :
    (snapshot?.notes ?? []).filter(n => !n.deletedAt && !n.archivedAt), [snapshot?.notes,summaries.data]);
  const currentId = noteId || opened || activeNotes[0]?.id;
  const detail = useQuery({
    queryKey:['server','note-detail',currentId], enabled:serverMode && !!currentId, retry:false, gcTime:0,
    queryFn:({signal}) => loadNote(currentId,signal),
  });
  const selectedNote = serverMode ? detail.data :
    noteId ? activeNotes.find(n => n.id === noteId) : activeNotes[0];
  useEffect(() => {
    if (serverMode && selectedNote?.id && !noteId) setOpened(selectedNote.id);
  },[noteId,selectedNote?.id]);

  const draft = useNoteDraft(selectedNote?.id);
  const [review, setReview] = useState<Note>();
  const [editorKey, setEditorKey] = useState(0);
  const [checking, setChecking] = useState(false);
  useEffect(() => {
    setReview(undefined);
    if (serverMode && selectedNote) return bindNoteEditor(selectedNote);
  }, [selectedNote?.id]);

  async function compareNote(note: Note, approved?: Note) {
    setChecking(true);
    try {
      if (!approved) {
        setReview(await request<Note>('notes/' + encodeURIComponent(note.id)));
        return;
      }
      const current = await acceptReviewedNote(approved, () => isCurrentDraft(note.id, draft));
      client.setQueryData(['server','note-detail',current.id],current);
      discardNoteDraft(current.id);
      setTitleDraft(current.title);
      setReview(undefined);
      setEditorKey(key => key + 1);
      await Promise.all([refetch(), detail.refetch()]);
    } catch {
      setReview(undefined);
      pushToast({title: 'Unable to confirm the current version. Compare again.', variant: 'error'});
    } finally {
      setChecking(false);
    }
  }
  const [titleDraft, setTitleDraft] = useState('');

  useEffect(() => {
    if (selectedNote) {
      setTitleDraft(draft?.title ?? selectedNote.title);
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
      sortOrder: summaries.data?.total ?? activeNotes.length,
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
    if (serverMode || !search.trim()) return true;
    const q = search.toLowerCase();
    return n.title.toLowerCase().includes(q) || n.plainText.toLowerCase().includes(q);
  });

  const renderTree = (parent: string | null, depth = 0) => {
    const children = search.trim()
      ? parent === null
        ? filteredTreeNotes
        : []
      : filteredTreeNotes.filter(n => n.parentId === parent ||
          (serverMode && !parent && !filteredTreeNotes.some(candidate => candidate.id === n.parentId)));
    return children.map((n) => (
      <div key={n.id}>
        <div
          className={`group flex items-center justify-between gap-1 rounded-[6px] px-2 py-1.5 text-xs transition-colors ${
            selectedNote?.id === n.id
              ? 'bg-[var(--bg-active)] text-[var(--text-primary)] font-medium'
              : 'text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]'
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
            disabled={createNote.isPending} onClick={() => void handleCreateNote(n.id)}
            className="opacity-0 group-hover:opacity-100 p-0.5 hover:text-[var(--accent-primary)] cursor-pointer"
          >
            <Plus className="w-3 h-3" />
          </button>
        </div>
        {!search.trim() && renderTree(n.id, depth + 1)}
      </div>
    ));
  };

  const showNavPane = !focusModeFullScreen && !navCollapsed;

  return (
    <div className="space-y-5 w-full">
      {!focusModeFullScreen && (
        <PageHeader
          eyebrow="Knowledge Editorial"
          title={
            <span className="inline-flex items-center gap-2.5">
              <FileText className="w-5 h-5 text-[var(--accent-starlight)]" />
              <span>Notes</span>
            </span>
          }
          actions={
            <div className="flex items-center gap-2">
              <Button
                size="sm"
                variant="secondary"
                icon={
                  navCollapsed ? (
                    <PanelLeftOpen className="w-3.5 h-3.5" />
                  ) : (
                    <PanelLeftClose className="w-3.5 h-3.5" />
                  )
                }
                aria-label={navCollapsed ? 'Show pages panel' : 'Hide pages panel'}
                onClick={() => setNavCollapsed((v) => !v)}
              >
                <span className="hidden sm:inline">{navCollapsed ? 'Pages' : 'Hide Pages'}</span>
              </Button>
              <Button
                size="sm"
                variant="primary"
                icon={<FilePlus2 className="w-3.5 h-3.5" />}
                disabled={createNote.isPending}
                onClick={() => void handleCreateNote(null)}
              >
                New Page
              </Button>
            </div>
          }
        />
      )}

      <div
        className={`grid gap-6 items-start ${
          showNavPane
            ? 'grid-cols-1 lg:grid-cols-[248px_minmax(0,1fr)]'
            : 'grid-cols-1 max-w-[820px] mx-auto w-full'
        }`}
      >
        {/* Collapsible Celestial Pages & Outline Rail */}
        {showNavPane && (
          <SpatialSurface level="panel" className="p-4 space-y-4 lg:sticky lg:top-4">
            <aside className="space-y-4">
              <div className="relative">
                <Search className="w-3.5 h-3.5 text-[var(--text-muted)] absolute left-2.5 top-2.5" />
                <input
                  type="text"
                  value={search}
                  maxLength={200}
                  onChange={(e) => {
                    setOffset(0);
                    setSearch(e.target.value);
                  }}
                  placeholder="Filter notes…"
                  aria-label="Filter notes"
                  className="h-8 w-full rounded-[var(--radius-sm)] border border-[var(--border-primary)] bg-[var(--bg-surface)] pl-8 pr-2.5 text-xs text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:border-[var(--border-active)] focus:outline-none"
                />
              </div>

              {serverMode && summaries.isError && (
                <Button size="xs" variant="danger" onClick={() => void summaries.refetch()}>
                  Retry note list
                </Button>
              )}
              {serverMode && detail.isError && (
                <Button size="xs" variant="danger" onClick={() => void detail.refetch()}>
                  Retry opening note
                </Button>
              )}
              {serverMode && summaries.data && (offset > 0 || summaries.data.total > pageSize) && (
                <div className="flex items-center justify-between gap-2 text-xs">
                  <Button size="xs" variant="ghost" disabled={!offset} onClick={() => setOffset(offset - pageSize)}>
                    Previous
                  </Button>
                  <span className="font-mono text-[11px] text-[var(--text-muted)]">
                    {summaries.data.total}
                  </span>
                  <Button
                    size="xs"
                    variant="ghost"
                    disabled={offset + pageSize >= summaries.data.total}
                    onClick={() => setOffset(offset + pageSize)}
                  >
                    Next
                  </Button>
                </div>
              )}

              <div className="space-y-0.5 max-h-[420px] overflow-y-auto pr-1">
                {activeNotes.length === 0 ? (
                  <p className="text-xs text-[var(--text-muted)] px-1 py-2">No notes yet.</p>
                ) : (
                  renderTree(null, 0)
                )}
              </div>

              {outline.length > 0 && (
                <div className="border-t border-[var(--border-subtle)] pt-3 space-y-1.5">
                  <div className="text-[10.5px] font-semibold uppercase tracking-[0.08em] text-[var(--text-muted)] px-1">
                    Outline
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
            </aside>
          </SpatialSurface>
        )}

        {/* Active Note Editor Workspace */}
        {!selectedNote ? (
          <MinimalEmptyState
            title="You haven't created any notes yet."
            description="Create a note to capture concepts, snippets, equations, and connected ideas."
            action={
              <Button
                variant="primary"
                size="sm"
                disabled={createNote.isPending}
                onClick={() => void handleCreateNote(null)}
              >
                Create note
              </Button>
            }
          />
        ) : (
          <SpatialSurface
            level="workspace"
            className={`p-5 sm:p-7 space-y-5 min-w-0 ${
              focusModeFullScreen ? 'max-w-[820px] mx-auto w-full shadow-[var(--shadow-lg)]' : ''
            }`}
          >
            {draft?.failed && <p role="alert">
              Unsaved changes are held in this tab. Copy your work before locking or reloading.
              {draft.conflict && ' The server version changed.'}
            </p>}
            {draft?.failed && <div className="space-y-2">
              <Button loading={checking} onClick={() => void compareNote(selectedNote)}>Compare server version</Button>
              {review?.id === selectedNote.id && <>
                <p>Server title — {review.title}</p>
                <textarea readOnly rows={6} className="w-full" aria-label="Server note source" value={review.contentHtml} />
                <Button variant="danger" disabled={checking || updateNote.isPending}
                  onClick={() => void compareNote(selectedNote, review)}>Discard my draft and use this version</Button>
              </>}
            </div>}
            {/* Open Document Title & Quiet Controls */}
            <div className="space-y-3 pb-3 border-b border-[var(--border-subtle)]">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                <input
                  type="text"
                  disabled={createNote.isPending}
                  value={titleDraft}
                  onChange={(e) => {
                    const nextTitle = e.target.value;
                    setTitleDraft(nextTitle);
                    updateNote.mutate({ id: selectedNote.id, patch: { title: nextTitle } });
                  }}
                  aria-label="Note title"
                  placeholder="Untitled note"
                  className="text-[26px] font-semibold tracking-tight bg-transparent text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:outline-none flex-1 min-w-0"
                />

                <div className="flex flex-wrap items-center gap-1 shrink-0">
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
                    variant="ghost"
                    icon={<History className="w-3.5 h-3.5" />}
                    onClick={() => setHistoryOpen(true)}
                  >
                    History ({selectedNote.revisions.length})
                  </Button>
                  <ContextualActions
                    menuLabel="Note options"
                    overflow={[
                      {
                        label: 'Export Markdown',
                        icon: <Download className="w-3.5 h-3.5" />,
                        onSelect: () =>
                          triggerTextDownload(
                            `${(selectedNote.title || 'note').replace(/[^a-z0-9_-]+/gi, '_')}.md`,
                            noteHtmlToMarkdown(selectedNote),
                            'text/markdown;charset=utf-8',
                          ),
                      },
                      {
                        label: 'Duplicate Page',
                        icon: <Copy className="w-3.5 h-3.5" />,
                        onSelect: () => {
                          void (async () => {
                            const dup = await createNote.mutateAsync({
                              ...selectedNote,
                              title: `${selectedNote.title} (Copy)`,
                              revisions: [],
                              pinned: false,
                            });
                            navigate(`/knowledge/notes/${dup.id}`);
                          })();
                        },
                      },
                      {
                        label: 'Inspect Metadata',
                        onSelect: () => inspectItem({ type: 'note', id: selectedNote.id }),
                      },
                      {
                        label: 'Move to Trash',
                        danger: true,
                        icon: <Trash2 className="w-3.5 h-3.5" />,
                        onSelect: () => {
                          void (async () => {
                            await deleteNote.mutateAsync(selectedNote.id);
                            pushToast({
                              title: 'Moved note to Trash',
                              variant: 'info',
                              actionLabel: 'Undo',
                              onAction: () => restoreNote.mutate(selectedNote.id),
                            });
                            navigate('/knowledge/notes');
                          })();
                        },
                      },
                    ]}
                  />
                </div>
              </div>

              {!focusModeFullScreen && (
                <div className="grid grid-cols-1 md:grid-cols-3 gap-3 pt-1 text-xs">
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
                    {serverMode && selectedNote.parentId && !activeNotes.some(n => n.id === selectedNote.parentId) &&
                      <option value={selectedNote.parentId}>Current parent · use Filter notes to find another</option>}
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
            </div>

            {/* Lazy-loaded Tiptap Editor */}
            <Suspense fallback={<Skeleton className="h-[460px] w-full" />}>
              <LazyNoteEditor
                key={selectedNote.id + editorKey}
                note={draft?.contentHtml !== undefined ? {...selectedNote, contentHtml:draft.contentHtml} : selectedNote}
                allNotes={activeNotes}
                fullScreen={focusModeFullScreen}
                onToggleFullScreen={() => setFocusModeFullScreen(!focusModeFullScreen)}
                onOutlineChange={setOutline}
                onDraft={serverMode ? html => stageNoteContent(selectedNote.id, html) : undefined}
                onSaveContent={(contentHtml) => {
                  if (!serverMode || hasStagedContent(selectedNote.id, contentHtml))
                    updateNote.mutate({ id: selectedNote.id, patch: { contentHtml } });
                }}
                onCreateLinkedNote={async (title) =>
                  createNote.mutateAsync({
                    title,
                    contentHtml: `<p>Linked from <strong>${selectedNote.title}</strong>.</p>`,
                    plainText: '',
                    parentId: null,
                    sortOrder: summaries.data?.total ?? activeNotes.length,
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
              <>
                <SectionDivider />
                <BacklinksPanel entityType="note" entityId={selectedNote.id} />
              </>
            )}
          </SpatialSurface>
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
