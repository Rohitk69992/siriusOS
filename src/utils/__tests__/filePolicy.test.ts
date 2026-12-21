import { describe, expect, it } from 'vitest';
import { zipSync } from 'fflate';
import { blobToArrayBuffer } from '@/utils/hash';
import {
  ACCEPTED_MIMES_BY_EXTENSION,
  MAX_ATTACHMENT_BYTES,
  SUPPORTED_ATTACHMENT_EXTENSIONS,
  validateAttachmentDescriptor,
  validateUploadFile,
  verifyClientZipHeader,
} from '@/utils/filePolicy';
import { MockWorkspaceService } from '@/services/mock/mockWorkspaceService';
import { assessSource } from '@/storage/migrationSource';
import { getSiriusDb, writeBlobRecord } from '@/storage/db';
import { createDefaultPreferences, createEmptySnapshot } from '@/storage/migrations';

function makeSyntheticZipBytes(): Uint8Array {
  return zipSync({ 'nested/notes.txt': new TextEncoder().encode('SiriusOS opaque zip payload') });
}

describe('synchronized file upload & ZIP security policy', () => {
  it('supports ZIP with canonical and Windows ZIP MIME types alongside core formats', () => {
    expect(SUPPORTED_ATTACHMENT_EXTENSIONS).toEqual(['pdf', 'png', 'jpg', 'jpeg', 'txt', 'md', 'zip']);
    expect(ACCEPTED_MIMES_BY_EXTENSION.zip).toEqual(['application/zip', 'application/x-zip-compressed']);

    const zipBytes = makeSyntheticZipBytes();
    const zipStd = new File([zipBytes as Uint8Array<ArrayBuffer>], 'bundle.zip', { type: 'application/zip' });
    const zipWin = new File([zipBytes as Uint8Array<ArrayBuffer>], 'bundle-win.zip', {
      type: 'application/x-zip-compressed',
    });

    const r1 = validateUploadFile(zipStd);
    const r2 = validateUploadFile(zipWin);
    expect(r1).toEqual({
      valid: true,
      cleanName: 'bundle.zip',
      extension: 'zip',
      fileKind: 'other',
      mimeType: 'application/zip',
    });
    expect(r2).toEqual({
      valid: true,
      cleanName: 'bundle-win.zip',
      extension: 'zip',
      fileKind: 'other',
      mimeType: 'application/x-zip-compressed',
    });
  });

  it('rejects unsupported extensions, conflicting MIMEs, empty/oversized payloads, and invalid ZIP headers', async () => {
    expect(
      validateUploadFile(new File(['mz'], 'tool.exe', { type: 'application/x-msdownload' })).valid,
    ).toBe(false);
    expect(
      validateUploadFile(new File(['docx'], 'notes.docx', { type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' })).valid,
    ).toBe(false);
    expect(
      validateUploadFile(new File([makeSyntheticZipBytes() as Uint8Array<ArrayBuffer>], 'spoof.zip', { type: 'text/plain' })).valid,
    ).toBe(false);
    expect(
      validateUploadFile(new File([], 'empty.zip', { type: 'application/zip' })).valid,
    ).toBe(false);
    expect(
      validateAttachmentDescriptor({
        originalName: 'big.zip',
        mimeType: 'application/zip',
        sizeBytes: MAX_ATTACHMENT_BYTES + 1,
      }).valid,
    ).toBe(false);

    const fakeZip = new File(['<html>not a zip archive</html>'], 'fake.zip', { type: 'application/zip' });
    await expect(verifyClientZipHeader(fakeZip)).rejects.toThrow('Invalid ZIP');
    await expect(
      verifyClientZipHeader(new File([makeSyntheticZipBytes() as Uint8Array<ArrayBuffer>], 'ok.zip', { type: 'application/zip' })),
    ).resolves.toBeUndefined();
  });

  it('preserves synthetic ZIP attachments in MockWorkspaceService and flags unsupported formats in assessSource', async () => {
    const service = new MockWorkspaceService();
    await service.resetWorkspace();

    const zipBytes = makeSyntheticZipBytes();
    const validZipFile = new File([zipBytes as Uint8Array<ArrayBuffer>], 'synthetic-bundle.zip', {
      type: 'application/x-zip-compressed',
    });
    const uploaded = await service.uploadFile(validZipFile);
    expect(uploaded.attachment.fileKind).toBe('other');
    expect(uploaded.attachment.mimeType).toBe('application/x-zip-compressed');
    expect(uploaded.attachment.sizeBytes).toBe(zipBytes.byteLength);

    const storedBlob = await service.getAttachmentBlob(uploaded.attachment.id);
    expect(storedBlob).not.toBeNull();
    expect(new Uint8Array(await blobToArrayBuffer(storedBlob!))).toEqual(zipBytes);

    await expect(
      service.uploadFile(new File(['not-zip-payload-padding-bytes'], 'fake.zip', { type: 'application/zip' })),
    ).rejects.toThrow('Invalid ZIP');
    await expect(
      service.uploadFile(new File(['exe'], 'evil.exe', { type: 'application/x-msdownload' })),
    ).rejects.toThrow('Unsupported');

    // Supported source reports 0 unsupported attachments
    const supportedReport = await assessSource(location.origin);
    expect(supportedReport.unsupportedAttachmentCount).toBe(0);
    expect(supportedReport.unsupportedAttachments).toEqual([]);

    // Unsupported historical attachment in IndexedDB is flagged before migration import
    const db = await getSiriusDb();
    const snap = createEmptySnapshot();
    const badId = '00000000-0000-4000-8000-000000000123';
    snap.attachments.push({
      id: badId,
      name: 'legacy-word',
      originalName: 'legacy-word.docx',
      mimeType: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
      sizeBytes: 4,
      fileKind: 'doc',
      contentHash: 'a'.repeat(64),
      collectionId: null,
      tagIds: [],
      favorite: false,
      createdAt: '2020-01-01T00:00:00Z',
      updatedAt: '2020-01-01T00:00:00Z',
    });
    await db.put('workspace', snap, 'snapshot');
    await db.put('workspace', createDefaultPreferences(), 'preferences');
    await db.put('workspace', { initialized: true, createdAt: '2020-01-01T00:00:00Z' }, 'meta');
    await writeBlobRecord({
      id: badId,
      blob: new Blob([new Uint8Array([1, 2, 3, 4])]),
      sizeBytes: 4,
      mimeType: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
      updatedAt: '2020-01-01T00:00:00Z',
    });

    const blockedReport = await assessSource(location.origin);
    expect(blockedReport.unsupportedAttachmentCount).toBe(1);
    expect(blockedReport.unsupportedAttachments[0].id).toBe(badId);
  });
});
