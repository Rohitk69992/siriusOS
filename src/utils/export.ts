import type { Collection, Note, Resource, Tag } from '@/types/domain';
import { stripHtmlToText } from './sanitize';

function escapeCsvCell(value: string): string {
  const normalized = value.replace(/\r?\n/g, ' ');
  if (/[",]/.test(normalized)) {
    return `"${normalized.replace(/"/g, '""')}"`;
  }
  return normalized;
}

export function exportResourcesToCsv(
  resources: Resource[],
  collections: Collection[],
  tags: Tag[],
): string {
  const colById = new Map(collections.map((c) => [c.id, c.name]));
  const tagById = new Map(tags.map((t) => [t.id, t.name]));
  const header = [
    'Title',
    'URL',
    'Platform',
    'ContentType',
    'Status',
    'Priority',
    'Collection',
    'Tags',
    'EstimatedMinutes',
    'ReasonForSaving',
    'PersonalNotes',
    'CreatedAt',
  ];
  const rows = resources.map((r) => [
    r.title,
    r.url,
    r.sourcePlatform,
    r.contentType,
    r.status,
    r.priority,
    r.collectionId ? (colById.get(r.collectionId) ?? '') : '',
    r.tagIds.map((id) => tagById.get(id) ?? '').filter(Boolean).join('; '),
    r.estimatedMinutes ? String(r.estimatedMinutes) : '',
    r.reasonForSaving,
    r.personalNotes,
    r.createdAt,
  ]);
  return [header, ...rows].map((row) => row.map(escapeCsvCell).join(',')).join('\r\n');
}

export function exportResourcesToMarkdown(
  resources: Resource[],
  collections: Collection[],
  tags: Tag[],
): string {
  const colById = new Map(collections.map((c) => [c.id, c.name]));
  const tagById = new Map(tags.map((t) => [t.id, t.name]));
  const lines = ['# SiriusOS Knowledge Vault Export', ''];
  for (const r of resources) {
    const col = r.collectionId ? colById.get(r.collectionId) : undefined;
    const tagNames = r.tagIds.map((id) => tagById.get(id)).filter(Boolean);
    lines.push(`## ${r.title}`);
    lines.push(`- **URL:** ${r.url}`);
    lines.push(`- **Platform / Type:** ${r.sourcePlatform} / ${r.contentType}`);
    lines.push(`- **Status:** ${r.status} | **Priority:** ${r.priority}`);
    if (col) lines.push(`- **Collection:** ${col}`);
    if (tagNames.length > 0) lines.push(`- **Tags:** ${tagNames.join(', ')}`);
    if (r.reasonForSaving) lines.push(`- **Why saved:** ${r.reasonForSaving}`);
    if (r.description) lines.push('', r.description);
    if (r.personalNotes) lines.push('', `> ${r.personalNotes}`);
    lines.push('');
  }
  return lines.join('\n');
}

export function noteHtmlToMarkdown(note: Note): string {
  const lines: string[] = [`# ${note.title || 'Untitled Note'}`, ''];
  const html = note.contentHtml || '';
  if (!html.trim()) {
    if (note.plainText) lines.push(note.plainText);
    return lines.join('\n');
  }
  const md = html
    .replace(/<h1[^>]*>(.*?)<\/h1>/gi, '# $1\n\n')
    .replace(/<h2[^>]*>(.*?)<\/h2>/gi, '## $1\n\n')
    .replace(/<h3[^>]*>(.*?)<\/h3>/gi, '### $1\n\n')
    .replace(/<pre[^>]*><code[^>]*>([\s\S]*?)<\/code><\/pre>/gi, '```\n$1\n```\n\n')
    .replace(/<code[^>]*>(.*?)<\/code>/gi, '`$1`')
    .replace(/<strong[^>]*>(.*?)<\/strong>/gi, '**$1**')
    .replace(/<b[^>]*>(.*?)<\/b>/gi, '**$1**')
    .replace(/<em[^>]*>(.*?)<\/em>/gi, '*$1*')
    .replace(/<li[^>]*>(.*?)<\/li>/gi, '- $1\n')
    .replace(/<blockquote[^>]*>([\s\S]*?)<\/blockquote>/gi, '> $1\n\n')
    .replace(/<hr\s*\/?>/gi, '\n---\n\n')
    .replace(/<a[^>]*href="([^"]*)"[^>]*>(.*?)<\/a>/gi, '[$2]($1)')
    .replace(/<\/p>/gi, '\n\n')
    .replace(/<br\s*\/?>/gi, '\n')
    .replace(/<[^>]+>/g, '');

  const cleaned = md
    .replace(/&nbsp;/g, ' ')
    .replace(/&amp;/g, '&')
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/\n{3,}/g, '\n\n')
    .trim();

  lines.push(cleaned || stripHtmlToText(html));
  return lines.join('\n');
}

export function triggerTextDownload(filename: string, content: string, mime = 'text/plain;charset=utf-8'): void {
  const blob = new Blob([content], { type: mime });
  triggerBlobDownload(filename, blob);
}

export function triggerBlobDownload(filename: string, blob: Blob): void {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  document.body.removeChild(anchor);
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
