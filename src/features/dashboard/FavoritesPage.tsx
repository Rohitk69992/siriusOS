import { Link } from 'react-router-dom';
import { Bookmark, FileText, FolderKanban, Library, Star } from 'lucide-react';
import { SpatialSurface } from '@/components/ui/SpatialSurface';
import {
  ContentSection,
  ItemRow,
  MinimalEmptyState,
  PageHeader,
} from '@/components/ui/WorkspacePrimitives';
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
    <div className="space-y-6">
      <PageHeader
        title={
          <>
            <Star className="w-5 h-5 text-[var(--status-warning)]" />
            Favorites
          </>
        }
        subtitle="Starred resources, notes, projects, and library files."
      />

      {total === 0 ? (
        <SpatialSurface level="workspace" className="p-6">
          <MinimalEmptyState
            title="No items have been added to your favorites."
            description="Star any resource, note, project, or file to keep it pinned here."
            action={
              <div className="flex items-center gap-3 text-[12.5px]">
                <Link to="/knowledge/vault" className="text-[var(--accent-primary)] hover:underline">
                  Open Knowledge Vault
                </Link>
                <Link to="/knowledge/notes" className="text-[var(--text-secondary)] hover:underline">
                  Open Notes
                </Link>
              </div>
            }
          />
        </SpatialSurface>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          {favResources.length > 0 && (
            <SpatialSurface level="workspace" className="p-4">
              <ContentSection title="Resources" count={favResources.length}>
                {favResources.map((r) => (
                  <ItemRow
                    key={r.id}
                    actions={<span className="text-[12px] text-[var(--text-muted)]">{r.sourcePlatform}</span>}
                  >
                    <Link
                      to={`/knowledge/vault/${r.id}`}
                      className="flex items-center gap-2.5 text-[14px] text-[var(--text-primary)] hover:text-[var(--accent-primary)]"
                    >
                      <Bookmark className="w-4 h-4 text-[var(--accent-primary)] shrink-0" />
                      <span className="truncate">{r.title}</span>
                    </Link>
                  </ItemRow>
                ))}
              </ContentSection>
            </SpatialSurface>
          )}

          {favNotes.length > 0 && (
            <SpatialSurface level="workspace" className="p-4">
              <ContentSection title="Notes" count={favNotes.length}>
                {favNotes.map((n) => (
                  <ItemRow key={n.id}>
                    <Link
                      to={`/knowledge/notes/${n.id}`}
                      className="flex items-center gap-2.5 text-[14px] text-[var(--text-primary)] hover:text-[var(--accent-primary)]"
                    >
                      <FileText className="w-4 h-4 text-[var(--accent-primary)] shrink-0" />
                      <span className="truncate">{n.title || 'Untitled note'}</span>
                    </Link>
                  </ItemRow>
                ))}
              </ContentSection>
            </SpatialSurface>
          )}

          {favProjects.length > 0 && (
            <SpatialSurface level="workspace" className="p-4">
              <ContentSection title="Projects" count={favProjects.length}>
                {favProjects.map((p) => (
                  <ItemRow
                    key={p.id}
                    actions={<span className="text-[12px] text-[var(--text-muted)]">{p.status}</span>}
                  >
                    <Link
                      to={`/execution/projects/${p.id}`}
                      className="flex items-center gap-2.5 text-[14px] text-[var(--text-primary)] hover:text-[var(--accent-primary)]"
                    >
                      <FolderKanban className="w-4 h-4 text-[var(--status-success)] shrink-0" />
                      <span className="truncate">{p.name}</span>
                    </Link>
                  </ItemRow>
                ))}
              </ContentSection>
            </SpatialSurface>
          )}

          {favFiles.length > 0 && (
            <SpatialSurface level="workspace" className="p-4">
              <ContentSection title="Digital Library" count={favFiles.length}>
                {favFiles.map((f) => (
                  <ItemRow
                    key={f.id}
                    actions={<span className="text-[12px] font-mono text-[var(--text-muted)] uppercase">{f.fileKind}</span>}
                  >
                    <Link
                      to={`/knowledge/library?item=${f.id}`}
                      className="flex items-center gap-2.5 text-[14px] text-[var(--text-primary)] hover:text-[var(--accent-primary)]"
                    >
                      <Library className="w-4 h-4 text-[var(--status-info)] shrink-0" />
                      <span className="truncate">{f.name}</span>
                    </Link>
                  </ItemRow>
                ))}
              </ContentSection>
            </SpatialSurface>
          )}
        </div>
      )}
    </div>
  );
}
