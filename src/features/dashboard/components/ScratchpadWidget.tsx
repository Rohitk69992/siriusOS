import { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Bookmark, FileText } from 'lucide-react';
import { Button } from '@/components/ui/Button';
import { useUpdatePreferences, useWorkspaceMutation } from '@/hooks/useWorkspaceData';
import { workspaceService } from '@/services/mock/mockWorkspaceService';
import { useUIStore } from '@/stores/useUIStore';
import type { WorkspacePreferences } from '@/types/settings';
import { formatTimestamp } from '@/utils/dates';
import { detectPlatformAndType, extractUrlsFromText, validateSafeUrl } from '@/utils/url';

function escapeHtml(text: string): string {
  return text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

export interface ScratchpadWidgetProps {
  prefs?: WorkspacePreferences;
}

export function ScratchpadWidget({ prefs }: ScratchpadWidgetProps) {
  const navigate = useNavigate();
  const updatePrefs = useUpdatePreferences();
  const pushToast = useUIStore((s) => s.pushToast);

  const persistedText = prefs?.quickScratchpad ?? '';
  const [draft, setDraft] = useState(persistedText);
  const [saveStatus, setSaveStatus] = useState<'idle' | 'saving' | 'saved'>('idle');

  const dirtyRef = useRef(false);
  const latestDraftRef = useRef(draft);
  const debounceTimerRef = useRef<number | null>(null);
  const lastRemoteRef = useRef(persistedText);

  latestDraftRef.current = draft;

  // Sync incoming external changes (e.g. initial load / restore) only when not actively editing
  useEffect(() => {
    if (!dirtyRef.current && persistedText !== lastRemoteRef.current) {
      lastRemoteRef.current = persistedText;
      setDraft(persistedText);
    }
  }, [persistedText]);

  const flushSave = useCallback(
    async (value: string) => {
      if (!dirtyRef.current) return;
      dirtyRef.current = false;
      setSaveStatus('saving');
      try {
        const nowIso = new Date().toISOString();
        await updatePrefs.mutateAsync({
          quickScratchpad: value,
          quickScratchpadUpdatedAt: nowIso,
        });
        lastRemoteRef.current = value;
        setSaveStatus('saved');
      } catch {
        dirtyRef.current = true;
        setSaveStatus('idle');
      }
    },
    [updatePrefs],
  );

  useEffect(() => {
    return () => {
      if (debounceTimerRef.current !== null) {
        window.clearTimeout(debounceTimerRef.current);
      }
      if (dirtyRef.current) {
        void workspaceService.updatePreferences({
          quickScratchpad: latestDraftRef.current,
          quickScratchpadUpdatedAt: new Date().toISOString(),
        });
      }
    };
  }, []);

  const handleChange = (nextValue: string) => {
    setDraft(nextValue);
    dirtyRef.current = true;
    setSaveStatus('saving');
    if (debounceTimerRef.current !== null) {
      window.clearTimeout(debounceTimerRef.current);
    }
    debounceTimerRef.current = window.setTimeout(() => {
      void flushSave(nextValue);
    }, 450);
  };

  const createNote = useWorkspaceMutation((p: Parameters<typeof workspaceService.createNote>[0]) =>
    workspaceService.createNote(p),
  );
  const createResource = useWorkspaceMutation(
    (p: Parameters<typeof workspaceService.createResource>[0]) =>
      workspaceService.createResource(p),
  );

  const handleConvertToNote = async () => {
    const clean = draft.trim();
    if (!clean) return;
    if (dirtyRef.current) await flushSave(draft);

    const lines = clean.split(/\r?\n/);
    const firstNonEmpty = lines.find((l) => l.trim().length > 0)?.trim() ?? 'Scratchpad Note';
    const title = firstNonEmpty.length > 64 ? `${firstNonEmpty.slice(0, 61)}…` : firstNonEmpty;
    const contentHtml = lines.map((line) => `<p>${escapeHtml(line)}</p>`).join('');

    const created = await createNote.mutateAsync({
      title,
      contentHtml,
      plainText: clean,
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

    pushToast({
      title: `Saved "${title}" to Notes`,
      variant: 'success',
      actionLabel: 'Open Note',
      onAction: () => navigate(`/knowledge/notes/${created.id}`),
    });
  };

  const handleConvertToResource = async () => {
    const clean = draft.trim();
    if (!clean) return;
    if (dirtyRef.current) await flushSave(draft);

    const extracted = extractUrlsFromText(clean);
    const candidate = extracted[0] ?? clean.split(/\s+/)[0] ?? '';
    const check = validateSafeUrl(candidate);
    if (!check.valid || !check.url || !check.normalizedUrl) {
      pushToast({
        title: 'No valid URL found in scratchpad',
        description: 'Include an http:// or https:// link to convert into a Knowledge Vault resource.',
        variant: 'warning',
      });
      return;
    }

    const det = detectPlatformAndType(check.url);
    const notesRemainder = clean.replace(candidate, '').trim();
    const created = await createResource.mutateAsync({
      title: det.suggestedTitle,
      url: check.url,
      normalizedUrl: check.normalizedUrl,
      contentType: det.contentType,
      sourcePlatform: det.platform,
      description: '',
      personalNotes: notesRemainder,
      keyTakeaways: '',
      reasonForSaving: 'Captured from Scratchpad',
      collectionId: prefs?.defaultCollectionId ?? null,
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

    pushToast({
      title: 'Saved URL to Knowledge Vault',
      variant: 'success',
      actionLabel: 'Open',
      onAction: () => navigate(`/knowledge/vault/${created.id}`),
    });
  };

  const handleExplicitClear = async () => {
    dirtyRef.current = false;
    if (debounceTimerRef.current !== null) {
      window.clearTimeout(debounceTimerRef.current);
    }
    setDraft('');
    lastRemoteRef.current = '';
    setSaveStatus('saved');
    await updatePrefs.mutateAsync({
      quickScratchpad: '',
      quickScratchpadUpdatedAt: new Date().toISOString(),
    });
  };

  const tz = prefs?.timezone ?? 'Asia/Kolkata';
  const df = prefs?.dateFormat ?? 'DD MMM YYYY';
  const hasContent = draft.trim().length > 0;

  return (
    <div className="space-y-2">
      <textarea
        aria-label="Quick scratchpad"
        value={draft}
        onChange={(e) => handleChange(e.target.value)}
        onBlur={() => {
          if (debounceTimerRef.current !== null) {
            window.clearTimeout(debounceTimerRef.current);
          }
          void flushSave(draft);
        }}
        rows={4}
        placeholder="Jot down quick thoughts, reminders, or URLs…"
        className="w-full resize-y min-h-[88px] max-h-[240px] rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)]/70 px-2.5 py-2 text-[12.5px] leading-relaxed text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:border-[var(--accent-border)] focus:outline-none transition-colors"
      />

      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
        <span className="font-mono text-[var(--text-muted)]" aria-live="polite">
          {saveStatus === 'saving'
            ? 'Saving…'
            : saveStatus === 'saved'
              ? 'Saved locally'
              : prefs?.quickScratchpadUpdatedAt
                ? `Saved ${formatTimestamp(prefs.quickScratchpadUpdatedAt, tz, df).split(' · ')[1] ?? 'locally'}`
                : 'Local autosave'}
        </span>

        {hasContent && (
          <div className="flex items-center gap-1">
            <Button
              size="xs"
              variant="ghost"
              icon={<FileText className="w-3 h-3" />}
              disabled={createNote.isPending}
              onClick={() => void handleConvertToNote()}
            >
              Note
            </Button>
            <Button
              size="xs"
              variant="ghost"
              icon={<Bookmark className="w-3 h-3" />}
              disabled={createResource.isPending}
              onClick={() => void handleConvertToResource()}
            >
              Resource
            </Button>
            <button
              type="button"
              onClick={() => void handleExplicitClear()}
              className="px-1.5 py-0.5 text-[11px] text-[var(--text-muted)] hover:text-[var(--status-error)] cursor-pointer transition-colors"
            >
              Clear
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
