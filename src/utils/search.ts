import type { EntityType, WorkspaceSnapshot } from '@/types/domain';

export interface GlobalSearchResult {
  id: string;
  entityType: EntityType;
  title: string;
  subtitle: string;
  route: string;
  score: number;
}

export function tokenizeSearchQuery(query: string): string[] {
  return query
    .trim()
    .toLowerCase()
    .split(/\s+/)
    .filter(Boolean);
}

export function matchesSearchTokens(haystack: string, tokens: string[]): boolean {
  if (tokens.length === 0) return true;
  const lower = haystack.toLowerCase();
  return tokens.every((token) => lower.includes(token));
}

export function highlightTextSegments(
  text: string,
  query: string,
): Array<{ text: string; match: boolean }> {
  const tokens = tokenizeSearchQuery(query);
  if (tokens.length === 0 || !text) {
    return [{ text, match: false }];
  }
  const escaped = tokens.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
  const regex = new RegExp(`(${escaped.join('|')})`, 'gi');
  const parts = text.split(regex);
  return parts
    .filter((p) => p.length > 0)
    .map((part) => ({
      text: part,
      match: tokens.some((t) => part.toLowerCase() === t),
    }));
}

export function searchWorkspaceSnapshot(
  snapshot: WorkspaceSnapshot,
  query: string,
  limit = 40,
): GlobalSearchResult[] {
  const tokens = tokenizeSearchQuery(query);
  if (tokens.length === 0) return [];

  const results: GlobalSearchResult[] = [];

  const scoreItem = (title: string, secondary: string): number => {
    const tLower = title.toLowerCase();
    const joined = `${title} ${secondary}`.toLowerCase();
    if (!matchesSearchTokens(joined, tokens)) return 0;
    if (tLower === query.trim().toLowerCase()) return 100;
    if (tLower.startsWith(tokens[0])) return 80;
    if (tokens.every((t) => tLower.includes(t))) return 65;
    return 40;
  };

  for (const r of snapshot.resources) {
    if (r.deletedAt) continue;
    const score = scoreItem(r.title, `${r.url} ${r.description} ${r.personalNotes}`);
    if (score > 0) {
      results.push({
        id: r.id,
        entityType: 'resource',
        title: r.title,
        subtitle: `${r.sourcePlatform} · ${r.status}`,
        route: `/knowledge/vault/${r.id}`,
        score,
      });
    }
  }

  for (const n of snapshot.notes) {
    if (n.deletedAt) continue;
    const score = scoreItem(n.title, n.plainText);
    if (score > 0) {
      results.push({
        id: n.id,
        entityType: 'note',
        title: n.title || 'Untitled note',
        subtitle: n.plainText.slice(0, 80) || 'Empty note',
        route: `/knowledge/notes/${n.id}`,
        score,
      });
    }
  }

  for (const a of snapshot.attachments) {
    if (a.deletedAt) continue;
    const score = scoreItem(a.name, `${a.originalName} ${a.extractedTextSnippet ?? ''}`);
    if (score > 0) {
      results.push({
        id: a.id,
        entityType: 'attachment',
        title: a.name,
        subtitle: `${a.fileKind.toUpperCase()} · Digital Library`,
        route: `/knowledge/library?item=${a.id}`,
        score,
      });
    }
  }

  for (const t of snapshot.tasks) {
    if (t.deletedAt) continue;
    const score = scoreItem(t.title, t.description);
    if (score > 0) {
      results.push({
        id: t.id,
        entityType: 'task',
        title: t.title,
        subtitle: `Task · ${t.status} · ${t.priority}`,
        route: `/execution/tasks?task=${t.id}`,
        score,
      });
    }
  }

  for (const p of snapshot.projects) {
    if (p.deletedAt) continue;
    const score = scoreItem(p.name, `${p.description} ${p.objective}`);
    if (score > 0) {
      results.push({
        id: p.id,
        entityType: 'project',
        title: p.name,
        subtitle: `Project · ${p.category} · ${p.status}`,
        route: `/execution/projects/${p.id}`,
        score,
      });
    }
  }

  for (const c of snapshot.collections) {
    if (c.deletedAt) continue;
    const score = scoreItem(c.name, c.description);
    if (score > 0) {
      results.push({
        id: c.id,
        entityType: 'collection',
        title: c.name,
        subtitle: 'Collection',
        route: `/knowledge/vault?collection=${c.id}`,
        score,
      });
    }
  }

  for (const track of snapshot.learningTracks) {
    if (track.deletedAt) continue;
    const trackScore = scoreItem(track.name, `${track.description} ${track.objective}`);
    if (trackScore > 0) {
      results.push({
        id: track.id,
        entityType: 'learning_track',
        title: track.name,
        subtitle: 'Learning Track',
        route: `/learning?track=${track.id}`,
        score: trackScore,
      });
    }
    for (const mod of track.modules) {
      for (const topic of mod.topics) {
        const topicScore = scoreItem(topic.title, `${topic.description} ${track.name}`);
        if (topicScore > 0) {
          results.push({
            id: topic.id,
            entityType: 'learning_topic',
            title: topic.title,
            subtitle: `${track.name} · ${mod.title}`,
            route: `/learning?track=${track.id}&topic=${topic.id}`,
            score: topicScore,
          });
        }
      }
    }
  }

  for (const g of snapshot.goals) {
    if (g.deletedAt) continue;
    const score = scoreItem(g.title, g.description);
    if (score > 0) {
      results.push({
        id: g.id,
        entityType: 'goal',
        title: g.title,
        subtitle: `Goal · ${g.horizon}`,
        route: `/learning/goals?goal=${g.id}`,
        score,
      });
    }
  }

  for (const db of snapshot.databases) {
    if (db.deletedAt) continue;
    const score = scoreItem(db.name, db.description);
    if (score > 0) {
      results.push({
        id: db.id,
        entityType: 'database',
        title: db.name,
        subtitle: `Database · ${db.records.length} records`,
        route: `/knowledge/databases?db=${db.id}`,
        score,
      });
    }
  }

  results.sort((a, b) => b.score - a.score || a.title.localeCompare(b.title));
  return results.slice(0, limit);
}
