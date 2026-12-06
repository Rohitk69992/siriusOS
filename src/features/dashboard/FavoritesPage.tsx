import { Link } from 'react-router-dom';
import { Bookmark, FileText, FolderKanban, Library, Star } from 'lucide-react';
import { Card } from '@/components/ui/Card';
import { EmptyState } from '@/components/ui/Feedback';
import { useWorkspaceSnapshot } from '@/hooks/useWorkspaceData';

export function FavoritesPage() {
  const { data: snapshot } = useWorkspaceSnapshot();
  if (!snapshot) return null;

  const favResources = snapshot.resources.filter((r) => !r.deletedAt && r.favorite);
  const favNotes = snapshot.notes.filter((n) => !n.deletedAt && n.favorite);
  const favProjects = snapshot.projects.filter((p) => !p.deletedAt && p.favorite);
  const favFiles = snapshot.attachments.filter((a) => !a.deletedAt && a.favorite);
  const total = favResources.length + favNotes.length + favProjects.length + favFiles.length;

  return (
    <div className="space-y-5">
      <div className="border-b border-[var(--border-subtle)] pb-3">
        <h1 className="text-[24px] font-semibold text-[var(--text-primary)] flex items-center gap-2">
          <Star className="w-5 h-5 text-[var(--status-warning)]" />
          Favorites
        </h1>
        <p className="text-xs text-[var(--text-secondary)]">
          Quick access to starred resources, notes, projects, and library files.
        </p>
      </div>

      {total === 0 ? (
        <EmptyState
          icon={<Star className="w-5 h-5" />}
          title="No items have been added to your favorites."
          description="Star any resource, note, project, or file to pin it here for quick access."
          action={
            <div className="flex items-center gap-2">
              <Link
                to="/knowledge/vault"
                className="text-xs font-medium text-[var(--accent-primary)] hover:underline"
              >
                Open Knowledge Vault
              </Link>
              <span className="text-[var(--text-muted)]">·</span>
              <Link
                to="/knowledge/notes"
                className="text-xs font-medium text-[var(--accent-primary)] hover:underline"
              >
                Open Notes
              </Link>
            </div>
          }
        />
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <Card className="space-y-2.5">
            <h2 className="text-sm font-semibold flex items-center gap-1.5">
              <Bookmark className="w-4 h-4 text-[var(--accent-primary)]" />
              Resources ({favResources.length})
            </h2>
            {favResources.map((r) => (
              <Link
                key={r.id}
                to={`/knowledge/vault/${r.id}`}
                className="block rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-2.5 py-2 text-xs hover:bg-[var(--bg-hover)]"
              >
                <div className="font-medium text-[var(--text-primary)]">{r.title}</div>
                <div className="text-[11px] text-[var(--text-muted)] truncate">{r.url}</div>
              </Link>
            ))}
          </Card>

          <Card className="space-y-2.5">
            <h2 className="text-sm font-semibold flex items-center gap-1.5">
              <FileText className="w-4 h-4 text-[var(--accent-primary)]" />
              Notes ({favNotes.length})
            </h2>
            {favNotes.map((n) => (
              <Link
                key={n.id}
                to={`/knowledge/notes/${n.id}`}
                className="block rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-2.5 py-2 text-xs hover:bg-[var(--bg-hover)]"
              >
                <div className="font-medium text-[var(--text-primary)]">{n.title || 'Untitled note'}</div>
                <div className="text-[11px] text-[var(--text-muted)] truncate">{n.plainText}</div>
              </Link>
            ))}
          </Card>

          <Card className="space-y-2.5">
            <h2 className="text-sm font-semibold flex items-center gap-1.5">
              <FolderKanban className="w-4 h-4 text-[var(--status-success)]" />
              Projects ({favProjects.length})
            </h2>
            {favProjects.map((p) => (
              <Link
                key={p.id}
                to={`/execution/projects/${p.id}`}
                className="block rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-2.5 py-2 text-xs hover:bg-[var(--bg-hover)]"
              >
                <div className="font-medium text-[var(--text-primary)]">{p.name}</div>
                <div className="text-[11px] text-[var(--text-muted)] truncate">{p.objective}</div>
              </Link>
            ))}
          </Card>

          <Card className="space-y-2.5">
            <h2 className="text-sm font-semibold flex items-center gap-1.5">
              <Library className="w-4 h-4 text-[var(--status-info)]" />
              Digital Library ({favFiles.length})
            </h2>
            {favFiles.map((f) => (
              <Link
                key={f.id}
                to={`/knowledge/library?item=${f.id}`}
                className="block rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-2.5 py-2 text-xs hover:bg-[var(--bg-hover)]"
              >
                <div className="font-medium text-[var(--text-primary)]">{f.name}</div>
                <div className="text-[11px] text-[var(--text-muted)] uppercase">{f.fileKind}</div>
              </Link>
            ))}
          </Card>
        </div>
      )}
    </div>
  );
}
