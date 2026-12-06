import type { ResourceContentType, SourcePlatform } from '@/types/domain';

const BLOCKED_SCHEMES = ['javascript:', 'data:', 'vbscript:', 'file:', 'about:'];

const TRACKING_QUERY_PARAMS = new Set([
  'utm_source',
  'utm_medium',
  'utm_campaign',
  'utm_term',
  'utm_content',
  'utm_id',
  'fbclid',
  'gclid',
  'mc_cid',
  'mc_eid',
  'igshid',
]);

export interface UrlValidationResult {
  valid: boolean;
  url?: string;
  normalizedUrl?: string;
  error?: string;
}

/**
 * Validates that a URL uses an explicit safe HTTP/HTTPS scheme and well-formed host.
 */
export function validateSafeUrl(rawInput: string): UrlValidationResult {
  const trimmed = rawInput.trim();
  if (!trimmed) {
    return { valid: false, error: 'URL is required.' };
  }

  const lower = trimmed.toLowerCase();
  if (BLOCKED_SCHEMES.some((scheme) => lower.startsWith(scheme))) {
    return { valid: false, error: 'Unsupported or unsafe URL scheme.' };
  }

  const candidate = /^https?:\/\//i.test(trimmed)
    ? trimmed
    : /^[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}(\/.*)?$/.test(trimmed)
      ? `https://${trimmed}`
      : trimmed;

  try {
    const parsed = new URL(candidate);
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
      return { valid: false, error: 'Only http:// and https:// URLs are allowed.' };
    }
    if (!parsed.hostname || !parsed.hostname.includes('.')) {
      if (parsed.hostname !== 'localhost') {
        return { valid: false, error: 'Please enter a valid domain name.' };
      }
    }
    const cleanHref = parsed.href;
    return {
      valid: true,
      url: cleanHref,
      normalizedUrl: normalizeUrlForDedupe(cleanHref),
    };
  } catch {
    return { valid: false, error: 'Invalid URL format.' };
  }
}

/**
 * Conservative URL normalization for duplicate detection.
 * Preserves meaningful query parameters (e.g. YouTube v, t, list; search q; id; page)
 * while removing only known tracking parameters and trailing slashes.
 */
export function normalizeUrlForDedupe(rawUrl: string): string {
  try {
    const parsed = new URL(rawUrl.trim());
    parsed.protocol = parsed.protocol.toLowerCase();
    parsed.hostname = parsed.hostname.toLowerCase().replace(/^www\./, '');

    if (
      (parsed.protocol === 'http:' && parsed.port === '80') ||
      (parsed.protocol === 'https:' && parsed.port === '443')
    ) {
      parsed.port = '';
    }

    // Normalize youtu.be/<id> into youtube.com/watch?v=<id> for clean duplicate matching
    if (parsed.hostname === 'youtu.be' && parsed.pathname.length > 1) {
      const videoId = parsed.pathname.slice(1).split('/')[0];
      const next = new URL('https://youtube.com/watch');
      next.searchParams.set('v', videoId);
      for (const [k, v] of parsed.searchParams.entries()) {
        if (!TRACKING_QUERY_PARAMS.has(k.toLowerCase()) && k !== 'si') {
          next.searchParams.set(k, v);
        }
      }
      return next.toString();
    }

    if (parsed.pathname.length > 1 && parsed.pathname.endsWith('/')) {
      parsed.pathname = parsed.pathname.slice(0, -1);
    }

    const keptEntries: Array<[string, string]> = [];
    for (const [key, value] of parsed.searchParams.entries()) {
      const lowerKey = key.toLowerCase();
      if (TRACKING_QUERY_PARAMS.has(lowerKey)) continue;
      if (parsed.hostname.includes('youtube.com') && lowerKey === 'si') continue;
      keptEntries.push([key, value]);
    }

    keptEntries.sort(([aKey, aVal], [bKey, bVal]) => {
      if (aKey === bKey) return aVal.localeCompare(bVal);
      return aKey.localeCompare(bKey);
    });

    const nextParams = new URLSearchParams();
    for (const [k, v] of keptEntries) {
      nextParams.append(k, v);
    }
    parsed.search = nextParams.toString() ? `?${nextParams.toString()}` : '';

    // Keep SPA hash routes (#/...) while stripping plain anchor fragments
    if (parsed.hash && !parsed.hash.startsWith('#/')) {
      parsed.hash = '';
    }

    return parsed.toString();
  } catch {
    return rawUrl.trim().toLowerCase();
  }
}

export function detectPlatformAndType(rawUrl: string): {
  platform: SourcePlatform;
  contentType: ResourceContentType;
  suggestedTitle: string;
} {
  try {
    const parsed = new URL(rawUrl);
    const host = parsed.hostname.toLowerCase().replace(/^www\./, '');
    const path = parsed.pathname.toLowerCase();

    if (host === 'youtube.com' || host === 'm.youtube.com' || host === 'youtu.be') {
      return {
        platform: 'youtube',
        contentType: 'youtube',
        suggestedTitle: `YouTube Video (${parsed.searchParams.get('v') ?? (parsed.pathname.slice(1) || 'Watch')})`,
      };
    }
    if (host.endsWith('linkedin.com')) {
      return {
        platform: 'linkedin',
        contentType: 'linkedin',
        suggestedTitle: 'LinkedIn Post / Article',
      };
    }
    if (host === 'github.com' || host.endsWith('.github.io')) {
      const segments = parsed.pathname.split('/').filter(Boolean);
      const repoLabel = segments.length >= 2 ? `${segments[0]}/${segments[1]}` : host;
      return {
        platform: 'github',
        contentType: host === 'github.com' ? 'github' : 'documentation',
        suggestedTitle: repoLabel,
      };
    }
    if (host === 'arxiv.org') {
      const id = parsed.pathname.split('/').filter(Boolean).pop() ?? 'Paper';
      return {
        platform: 'arxiv',
        contentType: 'paper',
        suggestedTitle: `arXiv:${id}`,
      };
    }
    if (host.endsWith('medium.com')) {
      return { platform: 'medium', contentType: 'article', suggestedTitle: slugToTitle(parsed.pathname) };
    }
    if (host.endsWith('substack.com')) {
      return { platform: 'substack', contentType: 'blog', suggestedTitle: slugToTitle(parsed.pathname) };
    }
    if (path.endsWith('.pdf')) {
      return { platform: 'web', contentType: 'pdf', suggestedTitle: slugToTitle(parsed.pathname) };
    }
    if (host.startsWith('docs.') || host.includes('developer.') || path.includes('/docs')) {
      return { platform: 'docs', contentType: 'documentation', suggestedTitle: `${host} — Docs` };
    }

    return {
      platform: 'web',
      contentType: 'website',
      suggestedTitle: slugToTitle(parsed.pathname) || host,
    };
  } catch {
    return { platform: 'web', contentType: 'other', suggestedTitle: rawUrl };
  }
}

function slugToTitle(pathname: string): string {
  const seg = pathname.split('/').filter(Boolean).pop();
  if (!seg) return '';
  return seg
    .replace(/\.[a-z0-9]+$/i, '')
    .replace(/[-_]+/g, ' ')
    .replace(/\b\w/g, (c) => c.toUpperCase())
    .trim();
}

/**
 * Extracts valid HTTP/HTTPS URLs from multiline plain text or mixed text.
 */
export function extractUrlsFromText(text: string): string[] {
  const matches = text.match(/https?:\/\/[^\s<>"'`)\]]+/gi) ?? [];
  const unique = new Set<string>();
  for (const m of matches) {
    const res = validateSafeUrl(m.replace(/[.,;!?]+$/, ''));
    if (res.valid && res.url) {
      unique.add(res.url);
    }
  }
  return Array.from(unique);
}
