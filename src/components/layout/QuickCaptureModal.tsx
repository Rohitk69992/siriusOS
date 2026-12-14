import { useState } from 'react';
import { FileUp, Inbox, Link2, StickyNote, CheckSquare } from 'lucide-react';
import { workspaceService } from '@/services/workspace';
import { useWorkspaceMutation, useWorkspaceSnapshot } from '@/hooks/useWorkspaceData';
import { useUIStore } from '@/stores/useUIStore';
import { Button } from '@/components/ui/Button';
import { Dialog } from '@/components/ui/Dialog';
import { Input, NativeSelect, Textarea } from '@/components/ui/Input';
import { detectPlatformAndType, extractUrlsFromText, validateSafeUrl } from '@/utils/url';
import { ACCEPTED_FILE_INPUT_ATTR, validateUploadFile } from '@/utils/filePolicy';
import { getTodayDateKey } from '@/utils/dates';

type CaptureMode = 'inbox' | 'resource' | 'task' | 'note';

export function QuickCaptureModal() {
  const open = useUIStore((s) => s.quickCaptureOpen);
  const setOpen = useUIStore((s) => s.setQuickCaptureOpen);
  const pushToast = useUIStore((s) => s.pushToast);
  const { data: snapshot } = useWorkspaceSnapshot();

  const [mode, setMode] = useState<CaptureMode>('inbox');
  const [textInput, setTextInput] = useState('');
  const [titleInput, setTitleInput] = useState('');
  const [collectionId, setCollectionId] = useState<string>('');
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const createInbox = useWorkspaceMutation((payload: Parameters<typeof workspaceService.createInboxItem>[0]) =>
    workspaceService.createInboxItem(payload),
  );
  const createResource = useWorkspaceMutation((payload: Parameters<typeof workspaceService.createResource>[0]) =>
    workspaceService.createResource(payload),
  );
  const createTask = useWorkspaceMutation((payload: Parameters<typeof workspaceService.createTask>[0]) =>
    workspaceService.createTask(payload),
  );
  const createNote = useWorkspaceMutation((payload: Parameters<typeof workspaceService.createNote>[0]) =>
    workspaceService.createNote(payload),
  );
  const uploadFile = useWorkspaceMutation((file: File) =>
    workspaceService.uploadFile(file, { collectionId: collectionId || null }),
  );

  const collections = (snapshot?.collections ?? []).filter((c) => !c.deletedAt && !c.archivedAt);

  const resetForm = () => {
    setTextInput('');
    setTitleInput('');
    setError(null);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    const raw = textInput.trim();
    if (!raw && !titleInput.trim()) {
      setError('Enter a URL, note, or task title to capture.');
      return;
    }

    setIsSubmitting(true);
    try {
      if (mode === 'inbox') {
        const urls = extractUrlsFromText(raw);
        if (urls.length > 1) {
          for (const url of urls) {
            const det = detectPlatformAndType(url);
            await createInbox.mutateAsync({
              kind: 'url',
              title: det.suggestedTitle,
              content: url,
              url,
              sourcePlatform: det.platform,
              status: 'unprocessed',
            });
          }
          pushToast({ title: `Captured ${urls.length} URLs to Inbox`, variant: 'success' });
        } else if (urls.length === 1) {
          const det = detectPlatformAndType(urls[0]);
          await createInbox.mutateAsync({
            kind: 'url',
            title: titleInput.trim() || det.suggestedTitle,
            content: raw,
            url: urls[0],
            sourcePlatform: det.platform,
            status: 'unprocessed',
          });
          pushToast({ title: 'Saved link to Inbox', variant: 'success' });
        } else {
          await createInbox.mutateAsync({
            kind: 'note',
            title: titleInput.trim() || raw.slice(0, 72),
            content: raw,
            status: 'unprocessed',
          });
          pushToast({ title: 'Captured note to Inbox', variant: 'success' });
        }
      } else if (mode === 'resource') {
        const check = validateSafeUrl(raw);
        if (!check.valid || !check.url || !check.normalizedUrl) {
          setError(check.error ?? 'Valid URL required for Knowledge Vault.');
          setIsSubmitting(false);
          return;
        }
        const det = detectPlatformAndType(check.url);
        await createResource.mutateAsync({
          title: titleInput.trim() || det.suggestedTitle,
          url: check.url,
          normalizedUrl: check.normalizedUrl,
          contentType: det.contentType,
          sourcePlatform: det.platform,
          description: '',
          personalNotes: '',
          keyTakeaways: '',
          reasonForSaving: 'Quick capture',
          collectionId: collectionId || null,
          tagIds: [],
          priority: 'medium',
          status: 'unread',
          favorite: false,
          pinned: false,
          relatedNoteIds: [],
          relatedTaskIds: [],
          relatedProjectIds: [],
          relatedTopicIds: [],
          attachmentIds: [],
        });
        pushToast({ title: 'Saved resource to Knowledge Vault', variant: 'success' });
      } else if (mode === 'task') {
        const today = getTodayDateKey();
        await createTask.mutateAsync({
          title: titleInput.trim() || raw,
          description: titleInput.trim() ? raw : '',
          status: 'todo',
          priority: 'medium',
          dueDate: today,
          scheduledDate: today,
          subtasks: [],
          dependencyIds: [],
          projectId: null,
          goalId: null,
          learningTopicId: null,
          resourceIds: [],
          noteIds: [],
          tagIds: [],
          pinnedToday: false,
          sortOrder: 0,
        });
        pushToast({ title: 'Created task for Today', variant: 'success' });
      } else if (mode === 'note') {
        await createNote.mutateAsync({
          title: titleInput.trim() || 'Quick Note',
          contentHtml: `<p>${raw.replace(/</g, '&lt;').replace(/>/g, '&gt;')}</p>`,
          plainText: raw,
          parentId: null,
          sortOrder: 0,
          collectionId: collectionId || null,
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
        pushToast({ title: 'Created note', variant: 'success' });
      }

      resetForm();
      setOpen(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to capture item.');
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleFilesSelected = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    setError(null);
    setIsSubmitting(true);
    try {
      for (const file of Array.from(files)) {
        const policy = validateUploadFile(file);
        if (!policy.valid) {
          throw new Error(policy.reason);
        }
        const res = await uploadFile.mutateAsync(file);
        await createInbox.mutateAsync({
          kind: 'file_ref',
          title: res.attachment.name,
          content: `Uploaded ${res.attachment.fileKind} to Digital Library`,
          attachmentId: res.attachment.id,
          status: 'unprocessed',
        });
      }
      pushToast({ title: `Uploaded ${files.length} file(s)`, variant: 'success' });
      setOpen(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'File upload failed.');
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <Dialog
      open={open}
      onOpenChange={(val) => {
        if (!val) resetForm();
        setOpen(val);
      }}
      title="Quick Capture"
      description="Save a URL, multi-URL list, thought, task, or local file in seconds."
      maxWidth="md"
    >
      <div className="flex flex-wrap gap-1.5 mb-3">
        {(
          [
            { id: 'inbox', label: 'Inbox', icon: <Inbox className="w-3.5 h-3.5" /> },
            { id: 'resource', label: 'Vault URL', icon: <Link2 className="w-3.5 h-3.5" /> },
            { id: 'task', label: 'Task', icon: <CheckSquare className="w-3.5 h-3.5" /> },
            { id: 'note', label: 'Note', icon: <StickyNote className="w-3.5 h-3.5" /> },
          ] as const
        ).map((tab) => (
          <button
            key={tab.id}
            type="button"
            onClick={() => {
              setMode(tab.id);
              setError(null);
            }}
            className={`inline-flex items-center gap-1.5 rounded-[6px] border px-2.5 py-1 text-xs font-medium cursor-pointer transition-colors ${
              mode === tab.id
                ? 'bg-[var(--accent-soft)] border-[var(--accent-border)] text-[var(--accent-primary)]'
                : 'bg-[var(--bg-subtle)] border-[var(--border-primary)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
            }`}
          >
            {tab.icon}
            {tab.label}
          </button>
        ))}
      </div>

      <form onSubmit={handleSubmit} className="space-y-3">
        <Input
          label={mode === 'task' ? 'Task Title' : 'Title (optional for URLs)'}
          placeholder={
            mode === 'resource'
              ? 'Leave blank to infer from URL'
              : mode === 'task'
                ? 'e.g., Implement attention mask unit test'
                : 'Optional title...'
          }
          value={titleInput}
          onChange={(e) => setTitleInput(e.target.value)}
        />

        <Textarea
          label={
            mode === 'inbox'
              ? 'URL(s), quick note, or idea'
              : mode === 'resource'
                ? 'Resource URL (https://...)'
                : mode === 'task'
                  ? 'Description / details (optional)'
                  : 'Note content'
          }
          rows={mode === 'resource' ? 2 : 4}
          placeholder={
            mode === 'inbox'
              ? 'Paste one or multiple URLs (YouTube, GitHub, arXiv, LinkedIn) or jot a thought...'
              : mode === 'resource'
                ? 'https://...'
                : 'Write here...'
          }
          value={textInput}
          onChange={(e) => setTextInput(e.target.value)}
          error={error ?? undefined}
        />

        {(mode === 'resource' || mode === 'note') && (
          <NativeSelect
            label="Collection"
            value={collectionId}
            onChange={(e) => setCollectionId(e.target.value)}
          >
            <option value="">Unassigned</option>
            {collections.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </NativeSelect>
        )}

        <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-[var(--border-subtle)]">
          <label className="inline-flex items-center gap-1.5 rounded-[6px] border border-[var(--border-primary)] bg-[var(--bg-elevated)] px-2.5 py-1.5 text-xs text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer">
            <FileUp className="w-3.5 h-3.5" />
            <span>Attach local file(s)</span>
            <input
              type="file"
              multiple
              accept={ACCEPTED_FILE_INPUT_ATTR}
              className="sr-only"
              onChange={(e) => void handleFilesSelected(e.target.files)}
            />
          </label>

          <div className="flex items-center gap-2">
            <Button variant="ghost" onClick={() => setOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" loading={isSubmitting}>
              Save Capture
            </Button>
          </div>
        </div>
      </form>
    </Dialog>
  );
}
