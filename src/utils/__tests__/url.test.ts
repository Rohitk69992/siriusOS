import { describe, expect, it } from 'vitest';
import {
  detectPlatformAndType,
  extractUrlsFromText,
  normalizeUrlForDedupe,
  validateSafeUrl,
} from '@/utils/url';

describe('URL validation, normalization & platform detection', () => {
  it('accepts safe http/https URLs and rejects unsafe schemes', () => {
    expect(validateSafeUrl('https://github.com/karpathy/nanoGPT').valid).toBe(true);
    expect(validateSafeUrl('http://localhost:5173/notes').valid).toBe(true);
    expect(validateSafeUrl('javascript:alert(1)').valid).toBe(false);
    expect(validateSafeUrl('data:text/html,<script>alert(1)</script>').valid).toBe(false);
    expect(validateSafeUrl('file:///etc/passwd').valid).toBe(false);
    expect(validateSafeUrl('not a url').valid).toBe(false);
  });

  it('conservatively normalizes URLs without stripping meaningful query params', () => {
    const a = normalizeUrlForDedupe(
      'https://www.youtube.com/watch?v=kCc8FmEb1nY&utm_source=twitter&t=120s',
    );
    const b = normalizeUrlForDedupe('https://youtube.com/watch?t=120s&v=kCc8FmEb1nY&fbclid=xyz');
    expect(a).toBe(b);
    expect(a).toContain('v=kCc8FmEb1nY');
    expect(a).toContain('t=120s');
    expect(a).not.toContain('utm_source');

    const yt1 = normalizeUrlForDedupe('https://youtu.be/kCc8FmEb1nY?si=abc123');
    const yt2 = normalizeUrlForDedupe('https://www.youtube.com/watch?v=kCc8FmEb1nY');
    expect(yt1).toBe(yt2);
  });

  it('detects source platform and content type accurately', () => {
    expect(detectPlatformAndType('https://www.youtube.com/watch?v=123')).toMatchObject({
      platform: 'youtube',
      contentType: 'youtube',
    });
    expect(detectPlatformAndType('https://github.com/facebook/react')).toMatchObject({
      platform: 'github',
      contentType: 'github',
      suggestedTitle: 'facebook/react',
    });
    expect(detectPlatformAndType('https://arxiv.org/abs/1706.03762')).toMatchObject({
      platform: 'arxiv',
      contentType: 'paper',
    });
    expect(detectPlatformAndType('https://www.linkedin.com/posts/someone-123')).toMatchObject({
      platform: 'linkedin',
      contentType: 'linkedin',
    });
  });

  it('extracts multiple valid URLs from mixed multiline text', () => {
    const extracted = extractUrlsFromText(
      'Check https://arxiv.org/abs/1706.03762, and also https://github.com/karpathy/nanoGPT!',
    );
    expect(extracted).toEqual([
      'https://arxiv.org/abs/1706.03762',
      'https://github.com/karpathy/nanoGPT',
    ]);
  });
});
