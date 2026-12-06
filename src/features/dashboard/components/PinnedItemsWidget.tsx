import { useMemo, useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { motion } from 'motion/react';
import {
  ArrowDown,
  ArrowUp,
  Bookmark,
  FileText,
  Folder,
  FolderKanban,
  GraduationCap,
  PinOff,
  Plus,
  Target,
} from 'lucide-react';
import { useUpdatePreferences, useWorkspaceMutation } from '@/hooks/useWorkspaceData';
import { workspaceService } from '@/services/mock/mockWorkspaceService';
import { MOTION_SPRINGS } from '@/styles/motion';
import type { EntityType, WorkspaceSnapshot } from '@/types/domain';
import type { WorkspacePreferences } from '@/types/settings';

interface ResolvedPinnedEntry {
  type: EntityType;
  id: string;
  title: string;
  route: string;
  kindLabel: string;
  icon: ReactNode;
  entityHasPinnedFlag?: boolean;
}

function getEntityIcon(type: EntityType): ReactNode {
  switch (type) {
    case 'note':
      return <FileText className="w-3.5 h-3.5 text-[var(--accent-primary)] shrink-0" />;
    case 'resource':
      return <Bookmark className="w-3.5 h-3.5 text-[var(--status-info)] shrink-0" />;
    case 'project':
      return <FolderKanban className="w-3.5 h-3.5 text-[var(--status-success)] shrink-0" />;
    case 'collection':
      return <Folder className="w-3.5 h-3.5 text-[var(--text-secondary)] shrink-0" />;
    case 'learning_track':
      return <GraduationCap className="w-3.5 h-3.5 text-[var(--accent-primary)] shrink-0" />;
    case 'goal':
      return <Target className="w-3.5 h-3.5 text-[var(--status-warning)] shrink-0" />;
    default:
      return <Bookmark className="w-3.5 h-3.5 text-[var(--text-muted)] shrink-0" />;
  }
}

export interface PinnedItemsWidgetProps {
  snapshot: WorkspaceSnapshot;
  prefs?: WorkspacePreferences;
}

export function PinnedItemsWidget({ snapshot, prefs }: PinnedItemsWidgetProps) {
  const updatePrefs = useUpdatePreferences();
  const [picking, setPicking] = useState(false);

  const updateNote = useWorkspaceMutation(
    ({ id, patch }: { id: string; patch: { pinned: boolean } }) =>
      workspaceService.updateNote(id, patch),
  );
  const updateResource = useWorkspaceMutation(
    ({ id, patch }: { id: string; patch: { pinned: boolean } }) =>
      workspaceService.updateResource(id, patch),
  );
  const updateProject = useWorkspaceMutation(
    ({ id, patch }: { id: string; patch: { pinned: boolean } }) =>
      workspaceService.updateProject(id, patch),
  );

  const { allCandidates, pinnedList } = useMemo(() => {
    const candidates = new Map<string, ResolvedPinnedEntry>();

    for (const n of snapshot.notes) {
      if (n.deletedAt || n.archivedAt) continue;
      candidates.set(`note:${n.id}`, {
        type: 'note',
        id: n.id,
        title: n.title || 'Untitled note',
        route: `/knowledge/notes/${n.id}`,
        kindLabel: 'Note',
        icon: getEntityIcon('note'),
        entityHasPinnedFlag: n.pinned,
      });
    }
    for (const r of snapshot.resources) {
      if (r.deletedAt || r.archivedAt) continue;
      candidates.set(`resource:${r.id}`, {
        type: 'resource',
        id: r.id,
        title: r.title,
        route: `/knowledge/vault/${r.id}`,
        kindLabel: 'Resource',
        icon: getEntityIcon('resource'),
        entityHasPinnedFlag: r.pinned,
      });
    }
    for (const p of snapshot.projects) {
      if (p.deletedAt || p.archivedAt) continue;
      candidates.set(`project:${p.id}`, {
        type: 'project',
        id: p.id,
        title: p.name,
        route: `/execution/projects/${p.id}`,
        kindLabel: 'Project',
        icon: getEntityIcon('project'),
        entityHasPinnedFlag: p.pinned,
      });
    }
    for (const c of snapshot.collections) {
      if (c.deletedAt || c.archivedAt) continue;
      candidates.set(`collection:${c.id}`, {
        type: 'collection',
        id: c.id,
        title: c.name,
        route: `/knowledge/vault?collection=${c.id}`,
        kindLabel: 'Collection',
        icon: getEntityIcon('collection'),
      });
    }
    for (const tr of snapshot.learningTracks) {
      if (tr.deletedAt || tr.archivedAt) continue;
      candidates.set(`learning_track:${tr.id}`, {
        type: 'learning_track',
        id: tr.id,
        title: tr.name,
        route: `/learning?track=${tr.id}`,
        kindLabel: 'Track',
        icon: getEntityIcon('learning_track'),
      });
    }
    for (const g of snapshot.goals) {
      if (g.deletedAt || g.archivedAt) continue;
      candidates.set(`goal:${g.id}`, {
        type: 'goal',
        id: g.id,
        title: g.title,
        route: '/learning/goals',
        kindLabel: 'Goal',
        icon: getEntityIcon('goal'),
      });
    }

    const ordered: ResolvedPinnedEntry[] = [];
    const seen = new Set<string>();

    for (const ref of prefs?.pinnedItemRefs ?? []) {
      const k = `${ref.type}:${ref.id}`;
      const match = candidates.get(k);
      if (match && !seen.has(k)) {
        ordered.push(match);
        seen.add(k);
      }
    }

    // Include entities marked pinned:true (e.g. from NotesPage) not yet explicitly in pinnedItemRefs
    for (const [k, entry] of candidates.entries()) {
      if (entry.entityHasPinnedFlag && !seen.has(k)) {
        ordered.push(entry);
        seen.add(k);
      }
    }

    const unpinnedOptions = Array.from(candidates.values()).filter(
      (entry) => !seen.has(`${entry.type}:${entry.id}`),
    );

    return { allCandidates: unpinnedOptions, pinnedList: ordered };
  }, [snapshot, prefs?.pinnedItemRefs]);

  const persistOrderedRefs = (entries: ResolvedPinnedEntry[]) => {
    updatePrefs.mutate({
      pinnedItemRefs: entries.map((e) => ({ type: e.type, id: e.id })),
    });
  };

  const handleMove = (index: number, delta: -1 | 1) => {
    const target = index + delta;
    if (target < 0 || target >= pinnedList.length) return;
    const copy = [...pinnedList];
    const [moved] = copy.splice(index, 1);
    copy.splice(target, 0, moved);
    persistOrderedRefs(copy);
  };

  const handleUnpin = (entry: ResolvedPinnedEntry) => {
    const remaining = pinnedList.filter(
      (e) => !(e.type === entry.type && e.id === entry.id),
    );
    persistOrderedRefs(remaining);
    if (entry.entityHasPinnedFlag) {
      if (entry.type === 'note') updateNote.mutate({ id: entry.id, patch: { pinned: false } });
      else if (entry.type === 'resource') updateResource.mutate({ id: entry.id, patch: { pinned: false } });
      else if (entry.type === 'project') updateProject.mutate({ id: entry.id, patch: { pinned: false } });
    }
  };

  const handlePinCandidate = (entry: ResolvedPinnedEntry) => {
    const next = [...pinnedList, entry];
    persistOrderedRefs(next);
    setPicking(false);
  };

  return (
    <div className="space-y-2">
      {pinnedList.length === 0 ? (
        <div className="space-y-1.5">
          <p className="text-[12px] text-[var(--text-muted)]">
            No pinned items yet. Pin notes, resources, projects, collections, tracks, or goals.
          </p>
        </div>
      ) : (
        <div className="divide-y divide-[var(--border-subtle)]">
          {pinnedList.map((entry, idx) => (
            <motion.div
              key={`${entry.type}:${entry.id}`}
              layout
              transition={MOTION_SPRINGS.crisp}
              className="group flex items-center justify-between gap-2 py-1.5"
            >
              <Link
                to={entry.route}
                title={`${entry.title} (${entry.kindLabel})`}
                className="flex items-center gap-2 min-w-0 flex-1 text-[12.5px] text-[var(--text-primary)] hover:text-[var(--accent-primary)] transition-colors"
              >
                {entry.icon}
                <span className="truncate">{entry.title}</span>
              </Link>
              <div className="flex items-center gap-0.5 shrink-0 opacity-100 sm:opacity-0 sm:group-hover:opacity-100 sm:focus-within:opacity-100 transition-opacity">
                <button
                  type="button"
                  aria-label={`Move ${entry.title} up`}
                  disabled={idx === 0}
                  onClick={() => handleMove(idx, -1)}
                  className="p-1 rounded hover:bg-[var(--bg-hover)] text-[var(--text-muted)] disabled:opacity-25 cursor-pointer"
                >
                  <ArrowUp className="w-3 h-3" />
                </button>
                <button
                  type="button"
                  aria-label={`Move ${entry.title} down`}
                  disabled={idx === pinnedList.length - 1}
                  onClick={() => handleMove(idx, 1)}
                  className="p-1 rounded hover:bg-[var(--bg-hover)] text-[var(--text-muted)] disabled:opacity-25 cursor-pointer"
                >
                  <ArrowDown className="w-3 h-3" />
                </button>
                <button
                  type="button"
                  aria-label={`Unpin ${entry.title}`}
                  onClick={() => handleUnpin(entry)}
                  className="p-1 rounded hover:bg-[var(--bg-hover)] text-[var(--text-muted)] hover:text-[var(--status-error)] cursor-pointer"
                >
                  <PinOff className="w-3 h-3" />
                </button>
              </div>
            </motion.div>
          ))}
        </div>
      )}

      {allCandidates.length > 0 && (
        <div>
          <button
            type="button"
            onClick={() => setPicking((v) => !v)}
            className="inline-flex items-center gap-1 text-[11.5px] font-medium text-[var(--accent-primary)] hover:underline cursor-pointer"
          >
            <Plus className="w-3 h-3" /> {picking ? 'Close picker' : 'Pin workspace item'}
          </button>

          {picking && (
            <div className="mt-2 max-h-40 overflow-y-auto rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] divide-y divide-[var(--border-subtle)]">
              {allCandidates.slice(0, 12).map((cand) => (
                <button
                  key={`${cand.type}:${cand.id}`}
                  type="button"
                  onClick={() => handlePinCandidate(cand)}
                  className="w-full flex items-center justify-between gap-2 px-2.5 py-1.5 text-left text-[12px] hover:bg-[var(--bg-hover)] cursor-pointer"
                >
                  <span className="flex items-center gap-2 min-w-0">
                    {cand.icon}
                    <span className="truncate text-[var(--text-primary)]">{cand.title}</span>
                  </span>
                  <span className="text-[10.5px] text-[var(--text-muted)] shrink-0">
                    {cand.kindLabel}
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
