import { useState } from 'react';
import { Plus, Tag as TagIcon, X } from 'lucide-react';
import { workspaceService } from '@/services/mock/mockWorkspaceService';
import { useWorkspaceMutation, useWorkspaceSnapshot } from '@/hooks/useWorkspaceData';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';

export function TagSelector({
  selectedTagIds,
  onChange,
  compact = false,
}: {
  selectedTagIds: string[];
  onChange: (nextTagIds: string[]) => void;
  compact?: boolean;
}) {
  const { data: snapshot } = useWorkspaceSnapshot();
  const [newTagInput, setNewTagInput] = useState('');
  const createTag = useWorkspaceMutation((name: string) => workspaceService.createTag(name));

  const tags = snapshot?.tags ?? [];
  const selectedTags = tags.filter((t) => selectedTagIds.includes(t.id));
  const availableTags = tags.filter((t) => !selectedTagIds.includes(t.id));

  const handleAddTag = async () => {
    const clean = newTagInput.trim().toLowerCase();
    if (!clean) return;
    const tag = await createTag.mutateAsync(clean);
    if (!selectedTagIds.includes(tag.id)) {
      onChange([...selectedTagIds, tag.id]);
    }
    setNewTagInput('');
  };

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-1.5">
        {selectedTags.map((tag) => (
          <Badge key={tag.id} variant="accent" icon={<TagIcon className="w-2.5 h-2.5" />}>
            <span>#{tag.name}</span>
            <button
              type="button"
              aria-label={`Remove tag ${tag.name}`}
              onClick={() => onChange(selectedTagIds.filter((id) => id !== tag.id))}
              className="ml-0.5 hover:text-[var(--text-primary)] cursor-pointer"
            >
              <X className="w-2.5 h-2.5" />
            </button>
          </Badge>
        ))}
        {selectedTags.length === 0 && (
          <span className="text-xs text-[var(--text-muted)]">No tags attached</span>
        )}
      </div>

      {!compact && availableTags.length > 0 && (
        <div className="flex flex-wrap gap-1">
          {availableTags.slice(0, 8).map((tag) => (
            <button
              key={tag.id}
              type="button"
              onClick={() => onChange([...selectedTagIds, tag.id])}
              className="rounded-[5px] border border-[var(--border-primary)] bg-[var(--bg-subtle)] px-1.5 py-0.5 text-[11px] text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
            >
              + {tag.name}
            </button>
          ))}
        </div>
      )}

      <div className="flex items-center gap-1.5">
        <input
          type="text"
          value={newTagInput}
          onChange={(e) => setNewTagInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              e.preventDefault();
              void handleAddTag();
            }
          }}
          placeholder="Add or create tag..."
          aria-label="New tag name"
          className="h-7.5 flex-1 rounded-[5px] border border-[var(--border-primary)] bg-[var(--bg-app)] px-2 text-xs text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:border-[var(--accent-primary)] focus:outline-none"
        />
        <Button
          size="xs"
          variant="secondary"
          icon={<Plus className="w-3 h-3" />}
          onClick={() => void handleAddTag()}
          disabled={!newTagInput.trim() || createTag.isPending}
        >
          Add
        </Button>
      </div>
    </div>
  );
}
