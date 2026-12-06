import type { ResourceContentType, SourcePlatform } from '@/types/domain';
import { detectPlatformAndType, validateSafeUrl } from '@/utils/url';

export interface SimulatedLinkMetadata {
  url: string;
  normalizedUrl: string;
  title: string;
  description: string;
  platform: SourcePlatform;
  contentType: ResourceContentType;
  estimatedMinutes?: number;
  isSimulatedPreview: true;
  note: string;
}

/**
 * Simulated Phase 1 URL metadata resolver.
 * Performs purely local domain/URL parsing without external scraping or third-party network calls.
 */
export async function fetchSimulatedLinkMetadata(rawUrl: string): Promise<SimulatedLinkMetadata> {
  await new Promise((resolve) => setTimeout(resolve, 80));
  const validation = validateSafeUrl(rawUrl);
  if (!validation.valid || !validation.url || !validation.normalizedUrl) {
    throw new Error(validation.error ?? 'Invalid URL');
  }

  const detected = detectPlatformAndType(validation.url);
  return {
    url: validation.url,
    normalizedUrl: validation.normalizedUrl,
    title: detected.suggestedTitle,
    description: '',
    platform: detected.platform,
    contentType: detected.contentType,
    estimatedMinutes: detected.contentType === 'youtube' ? 25 : detected.contentType === 'paper' ? 45 : 15,
    isSimulatedPreview: true,
    note: 'Metadata inferred locally from URL structure. Live page fetching is deferred to Phase 2 backend.',
  };
}
