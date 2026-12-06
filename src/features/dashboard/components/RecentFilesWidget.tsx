import { Link } from 'react-router-dom';
import { File, FileText, Image as ImageIcon } from 'lucide-react';
import type { Attachment, WorkspaceSnapshot } from '@/types/domain';
import { formatBytes } from '@/utils/hash';

function FileIcon({ kind }: { kind: Attachment['fileKind'] }) {
  if (kind === 'image') {
    return <ImageIcon className="w-3.5 h-3.5 text-[var(--status-info)] shrink-0" />;
  }
  if (kind === 'pdf' || kind === 'markdown' || kind === 'text') {
    return <FileText className="w-3.5 h-3.5 text-[var(--accent-primary)] shrink-0" />;
  }
  return <File className="w-3.5 h-3.5 text-[var(--text-muted)] shrink-0" />;
}

export interface RecentFilesWidgetProps {
  snapshot: WorkspaceSnapshot;
}

export function RecentFilesWidget({ snapshot }: RecentFilesWidgetProps) {
  const recentFiles = snapshot.attachments
    .filter((a) => !a.deletedAt && !a.archivedAt)
    .sort((a, b) => (b.lastOpenedAt ?? b.updatedAt).localeCompare(a.lastOpenedAt ?? a.updatedAt))
    .slice(0, 4);

  if (recentFiles.length === 0) {
    return (
      <div className="space-y-1.5">
        <p className="text-[12px] text-[var(--text-muted)]">No uploaded files yet.</p>
        <Link
          to="/knowledge/library"
          className="inline-block text-[11.5px] font-medium text-[var(--accent-primary)] hover:underline"
        >
          Open Library →
        </Link>
      </div>
    );
  }

  return (
    <div className="space-y-1.5">
      <div className="divide-y divide-[var(--border-subtle)]">
        {recentFiles.map((att) => (
          <Link
            key={att.id}
            to={`/knowledge/library?item=${att.id}`}
            title={att.name}
            className="flex items-center justify-between gap-2 py-1.5 text-[12.5px] hover:text-[var(--accent-primary)] transition-colors"
          >
            <span className="flex items-center gap-2 min-w-0">
              <FileIcon kind={att.fileKind} />
              <span className="truncate text-[var(--text-primary)]">{att.name}</span>
            </span>
            <span className="font-mono text-[10.5px] text-[var(--text-muted)] shrink-0">
              {formatBytes(att.sizeBytes)}
            </span>
          </Link>
        ))}
      </div>
      <div className="text-right">
        <Link
          to="/knowledge/library"
          className="text-[11.5px] text-[var(--text-muted)] hover:text-[var(--text-primary)] transition-colors"
        >
          All files →
        </Link>
      </div>
    </div>
  );
}
