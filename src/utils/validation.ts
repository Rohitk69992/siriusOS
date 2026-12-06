import type { Collection, Note, Task } from '@/types/domain';

export function wouldCreateCollectionCycle(
  collections: Collection[],
  collectionId: string,
  candidateParentId: string | null,
): boolean {
  if (!candidateParentId) return false;
  if (candidateParentId === collectionId) return true;
  const byId = new Map(collections.map((c) => [c.id, c]));
  let cursor: string | null | undefined = candidateParentId;
  const visited = new Set<string>();
  while (cursor) {
    if (cursor === collectionId) return true;
    if (visited.has(cursor)) return true;
    visited.add(cursor);
    cursor = byId.get(cursor)?.parentId ?? null;
  }
  return false;
}

export function wouldCreateNoteCycle(
  notes: Note[],
  noteId: string,
  candidateParentId: string | null,
): boolean {
  if (!candidateParentId) return false;
  if (candidateParentId === noteId) return true;
  const byId = new Map(notes.map((n) => [n.id, n]));
  let cursor: string | null | undefined = candidateParentId;
  const visited = new Set<string>();
  while (cursor) {
    if (cursor === noteId) return true;
    if (visited.has(cursor)) return true;
    visited.add(cursor);
    cursor = byId.get(cursor)?.parentId ?? null;
  }
  return false;
}

export function wouldCreateTaskDependencyCycle(
  tasks: Task[],
  taskId: string,
  candidateDependencyId: string,
): boolean {
  if (taskId === candidateDependencyId) return true;
  const byId = new Map(tasks.map((t) => [t.id, t]));
  const stack = [candidateDependencyId];
  const visited = new Set<string>();
  while (stack.length > 0) {
    const current = stack.pop()!;
    if (current === taskId) return true;
    if (visited.has(current)) continue;
    visited.add(current);
    const deps = byId.get(current)?.dependencyIds ?? [];
    for (const dep of deps) {
      stack.push(dep);
    }
  }
  return false;
}

export function detectShortcutConflict(
  shortcuts: Record<string, string>,
  targetAction: string,
  candidateCombo: string,
): string | null {
  const normalized = candidateCombo.trim().toLowerCase();
  if (!normalized) return null;
  for (const [action, combo] of Object.entries(shortcuts)) {
    if (action !== targetAction && combo.trim().toLowerCase() === normalized) {
      return action;
    }
  }
  return null;
}

export const RESERVED_BROWSER_SHORTCUTS = new Set([
  'ctrl+w',
  'ctrl+t',
  'ctrl+n',
  'ctrl+shift+t',
  'ctrl+r',
  'ctrl+l',
  'ctrl+tab',
]);
