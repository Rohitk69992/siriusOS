import type { WorkspaceSnapshot } from './domain';
import type { WorkspacePreferences } from './settings';

export const BACKUP_FORMAT_VERSION = 1;

export interface BackupFileEntry {
  id: string;
  name: string;
  mimeType: string;
  sizeBytes: number;
  contentHash: string;
  archivePath: string;
}

export interface BackupManifest {
  format: 'siriusos-backup-zip';
  formatVersion: number;
  workspaceSchemaVersion: number;
  exportedAt: string;
  appVersion: string;
  includesBinaryFiles: boolean;
  recordCounts: Record<string, number>;
  files: BackupFileEntry[];
}

export interface ParsedBackupArchive {
  manifest: BackupManifest;
  workspace: WorkspaceSnapshot;
  preferences: WorkspacePreferences;
  blobs: Map<string, Blob>;
}

export type RestoreMode = 'replace' | 'merge';

export interface RestoreResult {
  restoredRecords: number;
  restoredFiles: number;
  skippedDuplicates: number;
  mode: RestoreMode;
}
