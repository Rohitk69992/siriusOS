import { describe, expect, it } from 'vitest';
import type { Resource } from '@/types/domain';
import {
  markdownToSafeNoteDraft,
  parseBookmarksHtmlImport,
  parseCsvResourcesImport,
  parseUrlListImport,
} from '@/utils/import';
import { sanitizeRichHtml } from '@/utils/sanitize';

describe('HTML sanitization and import validation', () => {
  it('strips dangerous scripts and event handlers while preserving safe Tiptap attributes', () => {
    const dirty =
      '<p onclick="alert(1)">Hello <script>evil()</script><a href="javascript:alert(1)">bad</a> <a href="#note-123" data-wiki-link="true" data-note-id="123">Good Wiki</a></p><iframe src="https://evil.com"></iframe>';
    const clean = sanitizeRichHtml(dirty);

    expect(clean).not.toContain('<script');
    expect(clean).not.toContain('<iframe');
    expect(clean).not.toContain('onclick');
    expect(clean).not.toContain('javascript:');
    expect(clean).toContain('data-wiki-link="true"');
    expect(clean).toContain('data-note-id="123"');
  });

  it('validates URLs, CSV rows, and bookmarks while detecting duplicates', () => {
    const existing = [
      {
        id: 'r1',
        normalizedUrl: 'https://github.com/karpathy/nanoGPT',
      },
    ] as Resource[];

    const urlRows = parseUrlListImport(
      'https://github.com/karpathy/nanoGPT\njavascript:alert(1)\nhttps://arxiv.org/abs/1706.03762',
      existing,
    );
    expect(urlRows[0].duplicateOfExistingId).toBe('r1');
    expect(urlRows[1].error).toBeDefined();
    expect(urlRows[2].error).toBeUndefined();

    const csvRows = parseCsvResourcesImport(
      'title,url,description\nReact Docs,https://react.dev/reference/react,Official reference',
      existing,
    );
    expect(csvRows).toHaveLength(1);
    expect(csvRows[0].title).toBe('React Docs');

    const bmRows = parseBookmarksHtmlImport(
      '<DL><DT><A HREF="https://react.dev">React</A></DT><DT><A HREF="javascript:void(0)">Bad</A></DT></DL>',
      existing,
    );
    expect(bmRows).toHaveLength(1);
    expect(bmRows[0].title).toBe('React');

    const mdNote = markdownToSafeNoteDraft('study.md', '# Transformer Notes\n<script>alert(1)</script>Body line');
    expect(mdNote.title).toBe('Transformer Notes');
    expect(mdNote.contentHtml).not.toContain('<script>');
  });
});
