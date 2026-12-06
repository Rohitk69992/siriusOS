import type { BackupManifest, ParsedBackupArchive } from '@/types/backup';
import { BACKUP_FORMAT_VERSION } from '@/types/backup';
import type { WorkspaceSnapshot } from '@/types/domain';
import type { WorkspacePreferences } from '@/types/settings';
import JSZip from 'jszip';
import { blobToArrayBuffer } from '@/utils/hash';
import { migratePreferences, migrateWorkspaceSnapshot } from './migrations';

function sanitizeZipFilename(name: string): string {
  return name.replace(/[^a-zA-Z0-9._-]+/g, '_').slice(0, 80) || 'file.bin';
}

export async function createBackupZipBlob(
  snapshot: WorkspaceSnapshot,
  preferences: WorkspacePreferences,
  blobsById: Map<string, Blob>,
): Promise<{ blob: Blob; filename: string; manifest: BackupManifest }> {
  const zip = new JSZip();
  const activeOrTrashAttachments = snapshot.attachments;
  const fileEntries: BackupManifest['files'] = [];

  for (const att of activeOrTrashAttachments) {
    const fileBlob = blobsById.get(att.id);
    if (!fileBlob) continue;
    const archivePath = `files/${att.id}-${sanitizeZipFilename(att.originalName || att.name)}`;
    const bytes = new Uint8Array(await blobToArrayBuffer(fileBlob));
    zip.file(archivePath, bytes);
    fileEntries.push({
      id: att.id,
      name: att.name,
      mimeType: att.mimeType,
      sizeBytes: att.sizeBytes,
      contentHash: att.contentHash,
      archivePath,
    });
  }

  const manifest: BackupManifest = {
    format: 'siriusos-backup-zip',
    formatVersion: BACKUP_FORMAT_VERSION,
    workspaceSchemaVersion: snapshot.schemaVersion,
    exportedAt: new Date().toISOString(),
    appVersion: '0.1.0',
    includesBinaryFiles: true,
    recordCounts: {
      inbox: snapshot.inbox.length,
      resources: snapshot.resources.length,
      collections: snapshot.collections.length,
      tags: snapshot.tags.length,
      notes: snapshot.notes.length,
      attachments: snapshot.attachments.length,
      tasks: snapshot.tasks.length,
      projects: snapshot.projects.length,
      learningTracks: snapshot.learningTracks.length,
      learningSessions: snapshot.learningSessions.length,
      goals: snapshot.goals.length,
      calendarEvents: snapshot.calendarEvents.length,
      focusSessions: snapshot.focusSessions.length,
      databases: snapshot.databases.length,
    },
    files: fileEntries,
  };

  zip.file('manifest.json', JSON.stringify(manifest, null, 2));
  zip.file('workspace.json', JSON.stringify(snapshot, null, 2));
  zip.file('preferences.json', JSON.stringify(preferences, null, 2));

  const blob = await zip.generateAsync({
    type: 'blob',
    compression: 'DEFLATE',
    compressionOptions: { level: 6 },
  });

  const stamp = new Date().toISOString().slice(0, 10);
  return {
    blob,
    filename: `siriusos-backup-${stamp}.zip`,
    manifest,
  };
}

export async function parseAndValidateBackupZip(file: File): Promise<ParsedBackupArchive> {
  let zip: JSZip;
  try {
    const buf = await blobToArrayBuffer(file);
    zip = await JSZip.loadAsync(buf);
  } catch {
    throw new Error('Selected file is not a valid ZIP backup archive.');
  }

  const manifestEntry = zip.file('manifest.json');
  const workspaceEntry = zip.file('workspace.json');
  const prefsEntry = zip.file('preferences.json');

  if (!manifestEntry || !workspaceEntry) {
    throw new Error(
      'Backup archive is missing required manifest.json or workspace.json files.',
    );
  }

  let manifest: BackupManifest;
  let rawWorkspace: unknown;
  let rawPrefs: unknown = null;

  try {
    manifest = JSON.parse(await manifestEntry.async('string')) as BackupManifest;
    rawWorkspace = JSON.parse(await workspaceEntry.async('string'));
    if (prefsEntry) {
      rawPrefs = JSON.parse(await prefsEntry.async('string'));
    }
  } catch {
    throw new Error('Backup JSON payload is corrupted or unreadable.');
  }

  if (manifest.format !== 'siriusos-backup-zip') {
    throw new Error('Unrecognized backup format identifier in manifest.json.');
  }
  if (typeof manifest.formatVersion !== 'number' || manifest.formatVersion > BACKUP_FORMAT_VERSION) {
    throw new Error(`Unsupported backup format version (${String(manifest.formatVersion)}).`);
  }

  const workspace = migrateWorkspaceSnapshot(rawWorkspace);
  const preferences = migratePreferences(rawPrefs);
  const blobs = new Map<string, Blob>();

  if (Array.isArray(manifest.files)) {
    for (const entry of manifest.files) {
      const zipFile = zip.file(entry.archivePath);
      if (!zipFile) {
        throw new Error(`Backup archive is missing binary file payload: ${entry.name}`);
      }
      const data = await zipFile.async('uint8array');
      blobs.set(
        entry.id,
        new Blob([data.buffer as ArrayBuffer], { type: entry.mimeType || 'application/octet-stream' }),
      );
    }
  }

  return { manifest, workspace, preferences, blobs };
}
