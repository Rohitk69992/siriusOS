import type { FileKind } from '@/types/domain';
import { blobToArrayBuffer } from '@/utils/hash';

export const MAX_ATTACHMENT_BYTES = 50 * 1024 * 1024; // 50 MiB per attachment

export const SUPPORTED_ATTACHMENT_EXTENSIONS = [
  'pdf',
  'png',
  'jpg',
  'jpeg',
  'txt',
  'md',
  'zip',
] as const;

export type SupportedAttachmentExtension = (typeof SUPPORTED_ATTACHMENT_EXTENSIONS)[number];

export const CANONICAL_MIME_BY_EXTENSION: Record<SupportedAttachmentExtension, string> = {
  pdf: 'application/pdf',
  png: 'image/png',
  jpg: 'image/jpeg',
  jpeg: 'image/jpeg',
  txt: 'text/plain',
  md: 'text/markdown',
  zip: 'application/zip',
};

export const ACCEPTED_MIMES_BY_EXTENSION: Record<SupportedAttachmentExtension, readonly string[]> = {
  pdf: ['application/pdf'],
  png: ['image/png'],
  jpg: ['image/jpeg'],
  jpeg: ['image/jpeg'],
  txt: ['text/plain'],
  md: ['text/markdown'],
  zip: ['application/zip', 'application/x-zip-compressed'],
};

export const FILE_KIND_BY_EXTENSION: Record<SupportedAttachmentExtension, FileKind> = {
  pdf: 'pdf',
  png: 'image',
  jpg: 'image',
  jpeg: 'image',
  txt: 'text',
  md: 'markdown',
  zip: 'other',
};

export const ACCEPTED_FILE_INPUT_ATTR =
  '.pdf,.png,.jpg,.jpeg,.txt,.md,.zip,application/pdf,image/png,image/jpeg,text/plain,text/markdown,application/zip,application/x-zip-compressed';

export const SUPPORTED_FILES_DESCRIPTION =
  'PDF, PNG, JPEG, UTF-8 TXT, Markdown, or ZIP archives (50 MB max per file)';

const WINDOWS_RESERVED_STEM_RE = /^(con|nul|prn|aux|com\d|lpt\d)(\s*\..*|$)/i;
const FORBIDDEN_FILENAME_CHARS_RE = /[<>:"/\\|?*%\u0000-\u001f\u007f-\u009f]/;

export type AttachmentPolicyResult =
  | {
      valid: true;
      cleanName: string;
      extension: SupportedAttachmentExtension;
      fileKind: FileKind;
      mimeType: string;
    }
  | {
      valid: false;
      reason: string;
    };

function normalizeMime(raw: string | null | undefined): string {
  return (raw ?? '').split(';', 1)[0].trim().toLowerCase();
}

export function normalizeSafeFilename(rawName: string | null | undefined): string | null {
  const normalized = (rawName ?? '').normalize('NFC');
  if (
    !normalized ||
    new TextEncoder().encode(normalized).byteLength > 200 ||
    normalized.startsWith('.') ||
    normalized.startsWith(' ') ||
    normalized.endsWith('.') ||
    normalized.endsWith(' ') ||
    normalized.includes('..') ||
    !normalized.includes('.') ||
    FORBIDDEN_FILENAME_CHARS_RE.test(normalized) ||
    WINDOWS_RESERVED_STEM_RE.test(normalized)
  ) {
    return null;
  }
  return normalized;
}

/**
 * Validate attachment filename, size, declared MIME type, and expected FileKind
 * against the synchronized SiriusOS storage policy.
 */
export function validateAttachmentDescriptor(input: {
  originalName: string;
  mimeType?: string | null;
  fileKind?: FileKind;
  sizeBytes?: number;
  allowGenericFallback?: boolean;
}): AttachmentPolicyResult {
  const cleanName = normalizeSafeFilename(input.originalName);
  if (!cleanName) {
    return { valid: false, reason: 'Invalid attachment filename.' };
  }

  if (input.sizeBytes !== undefined) {
    if (!Number.isFinite(input.sizeBytes) || input.sizeBytes <= 0) {
      return { valid: false, reason: `"${cleanName}" is empty (0 bytes).` };
    }
    if (input.sizeBytes > MAX_ATTACHMENT_BYTES) {
      return { valid: false, reason: `"${cleanName}" exceeds the 50 MB file size limit.` };
    }
  }

  const rawExt = cleanName.split('.').pop()?.toLowerCase() ?? '';
  if (!(SUPPORTED_ATTACHMENT_EXTENSIONS as readonly string[]).includes(rawExt)) {
    return {
      valid: false,
      reason: `Unsupported file type ".${rawExt}". Allowed types: PDF, PNG, JPEG, TXT, MD, and ZIP.`,
    };
  }
  const extension = rawExt as SupportedAttachmentExtension;
  const acceptedMimes = ACCEPTED_MIMES_BY_EXTENSION[extension];
  const canonicalMime = CANONICAL_MIME_BY_EXTENSION[extension];
  const normMime = normalizeMime(input.mimeType);

  let resolvedMime: string;
  if (!normMime || normMime === 'application/octet-stream') {
    if (input.allowGenericFallback === false) {
      return { valid: false, reason: `Explicit supported MIME type required for .${extension}.` };
    }
    resolvedMime = canonicalMime;
  } else if (acceptedMimes.includes(normMime)) {
    resolvedMime = normMime;
  } else {
    return {
      valid: false,
      reason: `Unsupported or conflicting MIME type "${normMime}" for .${extension}.`,
    };
  }

  const expectedKind = FILE_KIND_BY_EXTENSION[extension];
  if (input.fileKind !== undefined && input.fileKind !== expectedKind) {
    return {
      valid: false,
      reason: `Attachment kind "${input.fileKind}" does not match .${extension}.`,
    };
  }

  return {
    valid: true,
    cleanName,
    extension,
    fileKind: expectedKind,
    mimeType: resolvedMime,
  };
}

export function validateUploadFile(file: File): AttachmentPolicyResult {
  return validateAttachmentDescriptor({
    originalName: file.name,
    mimeType: file.type,
    sizeBytes: file.size,
    allowGenericFallback: true,
  });
}

/**
 * Lightweight client-side ZIP container signature check without extracting archive contents.
 */
export async function verifyClientZipHeader(file: Blob): Promise<void> {
  if (file.size < 22) {
    throw new Error('Invalid or truncated ZIP archive.');
  }
  const head = new Uint8Array(await blobToArrayBuffer(file.slice(0, 4)));
  const isLocalHeader = head[0] === 0x50 && head[1] === 0x4b && head[2] === 0x03 && head[3] === 0x04;
  const isEmptyEocd = head[0] === 0x50 && head[1] === 0x4b && head[2] === 0x05 && head[3] === 0x06;
  if (!isLocalHeader && !isEmptyEocd) {
    throw new Error('Invalid ZIP file signature.');
  }
}
