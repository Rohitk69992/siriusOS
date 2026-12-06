import type { Note, Resource } from '@/types/domain';
import { escapeHtml, sanitizeRichHtml, stripHtmlToText } from './sanitize';
import {
  detectPlatformAndType,
  extractUrlsFromText,
  normalizeUrlForDedupe,
  validateSafeUrl,
} from './url';

export interface ParsedResourceImportRow {
  title: string;
  url: string;
  normalizedUrl: string;
  description: string;
  tags: string[];
  duplicateOfExistingId?: string;
  error?: string;
}

export function parseUrlListImport(
  rawText: string,
  existingResources: Resource[],
): ParsedResourceImportRow[] {
  const existingMap = new Map(
    existingResources.filter((r) => !r.deletedAt).map((r) => [r.normalizedUrl, r.id]),
  );
  const lines = rawText
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter(Boolean);

  const seenInBatch = new Set<string>();
  const rows: ParsedResourceImportRow[] = [];

  for (const line of lines) {
    const urls = extractUrlsFromText(line);
    const candidate = urls[0] ?? line;
    const validation = validateSafeUrl(candidate);
    if (!validation.valid || !validation.url || !validation.normalizedUrl) {
      rows.push({
        title: line.slice(0, 60),
        url: line,
        normalizedUrl: '',
        description: '',
        tags: [],
        error: validation.error ?? 'Invalid URL',
      });
      continue;
    }

    const detected = detectPlatformAndType(validation.url);
    const dupExisting = existingMap.get(validation.normalizedUrl);
    const dupBatch = seenInBatch.has(validation.normalizedUrl);
    seenInBatch.add(validation.normalizedUrl);

    rows.push({
      title: detected.suggestedTitle || validation.url,
      url: validation.url,
      normalizedUrl: validation.normalizedUrl,
      description: '',
      tags: [],
      duplicateOfExistingId: dupExisting ?? (dupBatch ? 'batch-duplicate' : undefined),
    });
  }

  return rows;
}

export function parseCsvResourcesImport(
  csvText: string,
  existingResources: Resource[],
): ParsedResourceImportRow[] {
  const lines = parseCsvLines(csvText);
  if (lines.length === 0) return [];
  const header = lines[0].map((h) => h.trim().toLowerCase());
  const urlCol = header.findIndex((h) => h === 'url' || h === 'link' || h === 'href');
  if (urlCol === -1) {
    return [
      {
        title: 'CSV Header Error',
        url: '',
        normalizedUrl: '',
        description: '',
        tags: [],
        error: 'CSV must contain a "url" (or "link") column header.',
      },
    ];
  }
  const titleCol = header.findIndex((h) => h === 'title' || h === 'name');
  const descCol = header.findIndex((h) => h === 'description' || h === 'notes');
  const tagsCol = header.findIndex((h) => h === 'tags');

  const existingMap = new Map(
    existingResources.filter((r) => !r.deletedAt).map((r) => [r.normalizedUrl, r.id]),
  );

  const rows: ParsedResourceImportRow[] = [];
  const seen = new Set<string>();

  for (let i = 1; i < lines.length; i += 1) {
    const cells = lines[i];
    const rawUrl = (cells[urlCol] ?? '').trim();
    if (!rawUrl) continue;
    const validation = validateSafeUrl(rawUrl);
    if (!validation.valid || !validation.url || !validation.normalizedUrl) {
      rows.push({
        title: (titleCol >= 0 ? cells[titleCol] : '') || rawUrl,
        url: rawUrl,
        normalizedUrl: '',
        description: '',
        tags: [],
        error: validation.error ?? 'Invalid URL',
      });
      continue;
    }

    const detected = detectPlatformAndType(validation.url);
    const title = (titleCol >= 0 ? cells[titleCol]?.trim() : '') || detected.suggestedTitle;
    const description = descCol >= 0 ? (cells[descCol]?.trim() ?? '') : '';
    const tags =
      tagsCol >= 0 && cells[tagsCol]
        ? cells[tagsCol]
            .split(/[;,]/)
            .map((t) => t.trim())
            .filter(Boolean)
        : [];

    const dupExisting = existingMap.get(validation.normalizedUrl);
    const dupBatch = seen.has(validation.normalizedUrl);
    seen.add(validation.normalizedUrl);

    rows.push({
      title,
      url: validation.url,
      normalizedUrl: validation.normalizedUrl,
      description,
      tags,
      duplicateOfExistingId: dupExisting ?? (dupBatch ? 'batch-duplicate' : undefined),
    });
  }
  return rows;
}

export function parseBookmarksHtmlImport(
  htmlText: string,
  existingResources: Resource[],
): ParsedResourceImportRow[] {
  const existingMap = new Map(
    existingResources.filter((r) => !r.deletedAt).map((r) => [r.normalizedUrl, r.id]),
  );
  const rows: ParsedResourceImportRow[] = [];
  const seen = new Set<string>();

  // Parse anchor tags without executing HTML in the main document
  const doc = new DOMParser().parseFromString(htmlText, 'text/html');
  const anchors = Array.from(doc.querySelectorAll('a[href]'));
  for (const anchor of anchors) {
    const href = anchor.getAttribute('href') ?? '';
    const validation = validateSafeUrl(href);
    if (!validation.valid || !validation.url || !validation.normalizedUrl) continue;
    const label = anchor.textContent?.trim() || detectPlatformAndType(validation.url).suggestedTitle;
    const dupExisting = existingMap.get(validation.normalizedUrl);
    const dupBatch = seen.has(validation.normalizedUrl);
    seen.add(validation.normalizedUrl);

    rows.push({
      title: label,
      url: validation.url,
      normalizedUrl: validation.normalizedUrl,
      description: 'Imported from browser bookmarks',
      tags: [],
      duplicateOfExistingId: dupExisting ?? (dupBatch ? 'batch-duplicate' : undefined),
    });
  }
  return rows;
}

export function markdownToSafeNoteDraft(
  filename: string,
  markdownText: string,
): Omit<Note, 'id' | 'createdAt' | 'updatedAt'> {
  const lines = markdownText.split(/\r?\n/);
  let title = filename.replace(/\.(md|markdown|txt)$/i, '').trim() || 'Imported Note';
  const bodyLines: string[] = [];

  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i];
    if (i === 0 && line.startsWith('# ')) {
      title = line.slice(2).trim() || title;
      continue;
    }
    bodyLines.push(line);
  }

  const rawHtml = bodyLines
    .map((line) => {
      if (line.startsWith('### ')) return `<h3>${escapeHtml(line.slice(4))}</h3>`;
      if (line.startsWith('## ')) return `<h2>${escapeHtml(line.slice(3))}</h2>`;
      if (line.startsWith('# ')) return `<h1>${escapeHtml(line.slice(2))}</h1>`;
      if (line.startsWith('> ')) return `<blockquote><p>${escapeHtml(line.slice(2))}</p></blockquote>`;
      if (line.startsWith('- ') || line.startsWith('* ')) {
        return `<ul><li><p>${escapeHtml(line.slice(2))}</p></li></ul>`;
      }
      if (!line.trim()) return '';
      return `<p>${escapeHtml(line)}</p>`;
    })
    .filter(Boolean)
    .join('\n');

  const safeHtml = sanitizeRichHtml(rawHtml || '<p></p>');
  return {
    title,
    contentHtml: safeHtml,
    plainText: stripHtmlToText(safeHtml),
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
  };
}

export function toResourceCreationPayload(
  row: ParsedResourceImportRow,
  collectionId: string | null = null,
): Omit<Resource, 'id' | 'createdAt' | 'updatedAt'> {
  const detected = detectPlatformAndType(row.url);
  return {
    title: row.title,
    url: row.url,
    normalizedUrl: row.normalizedUrl || normalizeUrlForDedupe(row.url),
    contentType: detected.contentType,
    sourcePlatform: detected.platform,
    description: row.description,
    personalNotes: '',
    keyTakeaways: '',
    reasonForSaving: 'Imported into Knowledge Vault',
    collectionId,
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
  };
}

function parseCsvLines(text: string): string[][] {
  const rows: string[][] = [];
  let row: string[] = [];
  let cell = '';
  let inQuotes = false;

  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i];
    const next = text[i + 1];
    if (inQuotes) {
      if (ch === '"' && next === '"') {
        cell += '"';
        i += 1;
      } else if (ch === '"') {
        inQuotes = false;
      } else {
        cell += ch;
      }
    } else if (ch === '"') {
      inQuotes = true;
    } else if (ch === ',') {
      row.push(cell);
      cell = '';
    } else if (ch === '\r' && next === '\n') {
      row.push(cell);
      rows.push(row);
      row = [];
      cell = '';
      i += 1;
    } else if (ch === '\n' || ch === '\r') {
      row.push(cell);
      rows.push(row);
      row = [];
      cell = '';
    } else {
      cell += ch;
    }
  }
  if (cell.length > 0 || row.length > 0) {
    row.push(cell);
    rows.push(row);
  }
  return rows;
}
