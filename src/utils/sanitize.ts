import DOMPurify from 'dompurify';

const ALLOWED_TAGS = [
  'p',
  'br',
  'strong',
  'b',
  'em',
  'i',
  'u',
  's',
  'code',
  'pre',
  'blockquote',
  'h1',
  'h2',
  'h3',
  'h4',
  'ul',
  'ol',
  'li',
  'hr',
  'a',
  'img',
  'table',
  'thead',
  'tbody',
  'tr',
  'th',
  'td',
  'details',
  'summary',
  'label',
  'input',
  'span',
  'div',
];

const ALLOWED_ATTR = [
  'href',
  'target',
  'rel',
  'src',
  'alt',
  'title',
  'class',
  'open',
  'data-type',
  'data-checked',
  'data-wiki-link',
  'data-note-id',
  'data-latex',
  'data-callout',
  'type',
  'checked',
  'disabled',
  'colspan',
  'rowspan',
];

/**
 * Sanitizes rich HTML content (from imports, clipboard paste, or stored notes)
 * to strip dangerous tags, scripts, inline event handlers, and unsafe URLs
 * while preserving safe Tiptap structural attributes (wiki-links, tasks, KaTeX).
 */
export function sanitizeRichHtml(html: string): string {
  return DOMPurify.sanitize(html, {
    ALLOWED_TAGS,
    ALLOWED_ATTR,
    FORBID_TAGS: [
      'script',
      'style',
      'iframe',
      'object',
      'embed',
      'form',
      'svg',
      'annotation-xml',
      'maction',
      'mglyph',
    ],
    FORBID_ATTR: [
      'onerror',
      'onload',
      'onclick',
      'onmouseover',
      'style',
      'xlink:href',
      'formaction',
    ],
    ALLOW_DATA_ATTR: false,
    ADD_ATTR: [
      'data-type',
      'data-checked',
      'data-wiki-link',
      'data-note-id',
      'data-latex',
      'data-callout',
    ],
  });
}

export function stripHtmlToText(html: string): string {
  if (!html) return '';
  return html
    .replace(/<[^>]+>/g, ' ')
    .replace(/&nbsp;/g, ' ')
    .replace(/&amp;/g, '&')
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/\s+/g, ' ')
    .trim();
}

export function escapeHtml(input: string): string {
  return input
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}
