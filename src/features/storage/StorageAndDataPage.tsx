import { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArchiveRestore,
  CheckCircle2,
  Database,
  Download,
  FileUp,
  HardDrive,
  Trash2,
} from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { ConfirmDialog } from '@/components/ui/Dialog';
import { NativeSelect, Textarea } from '@/components/ui/Input';
import { Checkbox, Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/Primitives';
import { useWorkspaceMutation, useWorkspaceSnapshot } from '@/hooks/useWorkspaceData';
import { workspaceService } from '@/services/mock/mockWorkspaceService';
import { estimateBrowserStorage, type WorkspaceMetaRecord } from '@/storage/db';
import { findAmbiguousLegacyCandidates } from '@/storage/demoCleanup';
import { useUIStore } from '@/stores/useUIStore';
import type { ParsedBackupArchive, RestoreMode } from '@/types/backup';
import { triggerBlobDownload, triggerTextDownload } from '@/utils/export';
import { formatBytes } from '@/utils/hash';
import {
  markdownToSafeNoteDraft,
  parseBookmarksHtmlImport,
  parseCsvResourcesImport,
  parseUrlListImport,
  toResourceCreationPayload,
  type ParsedResourceImportRow,
} from '@/utils/import';

export function StorageAndDataPage({ defaultTab = 'overview' }: { defaultTab?: string }) {
  const { data: snapshot } = useWorkspaceSnapshot();
  const pushToast = useUIStore((s) => s.pushToast);

  const [tab, setTab] = useState(defaultTab);
  const [browserEst, setBrowserEst] = useState<{
    supported: boolean;
    usageBytes?: number;
    quotaBytes?: number;
  }>({ supported: false });
  const [cleanupMeta, setCleanupMeta] = useState<WorkspaceMetaRecord | undefined>(undefined);
  const [selectedAmbiguousIds, setSelectedAmbiguousIds] = useState<string[]>([]);
  const [confirmAmbiguousOpen, setConfirmAmbiguousOpen] = useState(false);

  // Import state
  const [importFormat, setImportFormat] = useState<'urls' | 'csv' | 'bookmarks' | 'markdown' | 'json'>('urls');
  const [importText, setImportText] = useState('');
  const [previewRows, setPreviewRows] = useState<ParsedResourceImportRow[]>([]);
  const [importError, setImportError] = useState<string | null>(null);
  const [importSummary, setImportSummary] = useState<string | null>(null);

  // Restore ZIP state
  const [parsedBackup, setParsedBackup] = useState<ParsedBackupArchive | null>(null);
  const [restoreMode, setRestoreMode] = useState<RestoreMode>('replace');
  const [backupError, setBackupError] = useState<string | null>(null);
  const [confirmRestoreOpen, setConfirmRestoreOpen] = useState(false);

  // Clear workspace confirmation
  const [confirmEmptyOpen, setConfirmEmptyOpen] = useState(false);

  useEffect(() => {
    setTab(defaultTab);
  }, [defaultTab]);

  useEffect(() => {
    void estimateBrowserStorage().then(setBrowserEst);
    void workspaceService.getCleanupStatus().then(setCleanupMeta);
  }, [snapshot]);

  const clearWorkspace = useWorkspaceMutation(() => workspaceService.resetWorkspace(), {
    successToast: 'Workspace cleared to an empty state',
  });

  const removeAmbiguous = useWorkspaceMutation(async (ids: string[]) => {
    for (const id of ids) {
      await workspaceService.permanentlyDeleteEntity('resource', id);
    }
  });

  const bulkImportResources = useWorkspaceMutation(
    (items: Parameters<typeof workspaceService.bulkImportResources>[0]) =>
      workspaceService.bulkImportResources(items),
  );
  const bulkImportNotes = useWorkspaceMutation(
    (items: Parameters<typeof workspaceService.bulkImportNotes>[0]) =>
      workspaceService.bulkImportNotes(items),
  );
  const restoreArchive = useWorkspaceMutation(
    ({ parsed, mode }: { parsed: ParsedBackupArchive; mode: RestoreMode }) =>
      workspaceService.restoreBackupArchive(parsed, mode),
    { invalidatePreferences: true },
  );

  const ambiguousCandidates = useMemo(
    () => (snapshot ? findAmbiguousLegacyCandidates(snapshot) : []),
    [snapshot],
  );

  if (!snapshot) return null;

  const totalAttachmentBytes = snapshot.attachments.reduce((acc, a) => acc + a.sizeBytes, 0);

  const handlePreviewImport = () => {
    setImportError(null);
    setImportSummary(null);
    if (!importText.trim()) {
      setImportError('Paste content or select a file first.');
      return;
    }
    if (importFormat === 'urls') {
      setPreviewRows(parseUrlListImport(importText, snapshot.resources));
    } else if (importFormat === 'csv') {
      setPreviewRows(parseCsvResourcesImport(importText, snapshot.resources));
    } else if (importFormat === 'bookmarks') {
      setPreviewRows(parseBookmarksHtmlImport(importText, snapshot.resources));
    }
  };

  const handleExecuteResourceImport = async () => {
    const valid = previewRows.filter((r) => !r.error && !r.duplicateOfExistingId);
    if (valid.length === 0) {
      setImportError('No new valid non-duplicate records to import.');
      return;
    }
    const res = await bulkImportResources.mutateAsync(
      valid.map((r) => toResourceCreationPayload(r, null)),
    );
    setImportSummary(
      `Imported ${res.imported} resource(s). Skipped ${res.skippedDuplicates} duplicate(s).`,
    );
    setPreviewRows([]);
    setImportText('');
  };

  const handleFileImportRead = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    setImportError(null);
    setImportSummary(null);

    if (importFormat === 'markdown') {
      const drafts = [];
      for (const f of Array.from(files)) {
        const text = await f.text();
        drafts.push(markdownToSafeNoteDraft(f.name, text));
      }
      const res = await bulkImportNotes.mutateAsync(drafts);
      setImportSummary(`Imported ${res.imported} Markdown note(s).`);
      return;
    }

    if (importFormat === 'json') {
      try {
        const raw = JSON.parse(await files[0].text());
        if (Array.isArray(raw.resources)) {
          const validRows = raw.resources
            .filter((r: { url?: string }) => Boolean(r.url))
            .map((r: { title?: string; url: string; description?: string }) =>
              toResourceCreationPayload(
                {
                  title: r.title || r.url,
                  url: r.url,
                  normalizedUrl: '',
                  description: r.description || '',
                  tags: [],
                },
                null,
              ),
            );
          const res = await bulkImportResources.mutateAsync(validRows);
          setImportSummary(
            `Imported ${res.imported} resource(s) from JSON (${res.skippedDuplicates} duplicates skipped).`,
          );
        } else {
          setImportError(
            'JSON file does not contain a recognized "resources" array. For full workspace restore, upload a .zip backup archive under Backup & Restore.',
          );
        }
      } catch {
        setImportError('Invalid JSON file.');
      }
      return;
    }

    const text = await files[0].text();
    setImportText(text);
  };

  const handleExportZip = async () => {
    const { blob, filename } = await workspaceService.exportBackupArchive();
    triggerBlobDownload(filename, blob);
    pushToast({ title: `Exported complete ZIP backup (${filename})`, variant: 'success' });
  };

  const handleSelectBackupZip = async (files: FileList | null) => {
    setBackupError(null);
    setParsedBackup(null);
    const file = files?.[0];
    if (!file) return;
    try {
      const parsed = await workspaceService.parseBackupArchive(file);
      setParsedBackup(parsed);
    } catch (err) {
      setBackupError(err instanceof Error ? err.message : 'Invalid backup file.');
    }
  };

  return (
    <div className="space-y-5">
      <div className="border-b border-[var(--border-subtle)] pb-3">
        <h1 className="text-[24px] font-semibold text-[var(--text-primary)] flex items-center gap-2">
          <HardDrive className="w-5 h-5 text-[var(--accent-primary)]" />
          Storage, Import &amp; Backup
        </h1>
        <p className="text-xs text-[var(--text-secondary)]">
          Inspect IndexedDB usage, import/export personal records, and create portable ZIP backups.
        </p>
      </div>

      <Tabs value={tab} onValueChange={setTab}>
        <TabsList>
          <TabsTrigger value="overview">Storage Overview</TabsTrigger>
          <TabsTrigger value="import-export">Import &amp; Export</TabsTrigger>
          <TabsTrigger value="backup">Backup &amp; Restore (.zip)</TabsTrigger>
        </TabsList>

        <TabsContent value="overview" className="pt-4 space-y-4">
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
            <StatCard label="Resources" value={snapshot.resources.length} />
            <StatCard label="Notes" value={snapshot.notes.length} />
            <StatCard label="Tasks" value={snapshot.tasks.length} />
            <StatCard label="Projects" value={snapshot.projects.length} />
            <StatCard label="Uploaded Files" value={snapshot.attachments.length} />
            <StatCard label="App File Bytes" value={formatBytes(totalAttachmentBytes)} />
          </div>

          {cleanupMeta?.lastCleanupRemovedCount !== undefined &&
            cleanupMeta.lastCleanupRemovedCount > 0 && (
              <div className="flex items-start gap-2 rounded-[8px] border border-[var(--accent-border)] bg-[var(--accent-soft)] p-3 text-xs">
                <CheckCircle2 className="w-4 h-4 text-[var(--accent-primary)] shrink-0 mt-0.5" />
                <div>
                  <span className="font-semibold text-[var(--text-primary)]">
                    One-time legacy demo cleanup completed
                  </span>
                  <p className="text-[var(--text-secondary)] mt-0.5">
                    Removed {cleanupMeta.lastCleanupRemovedCount} legacy seeded demonstration item(s) while preserving your personal records and uploaded files.
                  </p>
                </div>
              </div>
            )}

          {ambiguousCandidates.length > 0 && (
            <Card className="space-y-3 border-[var(--status-warning)]">
              <div className="flex items-center justify-between gap-2">
                <div>
                  <h2 className="text-sm font-semibold text-[var(--status-warning)]">
                    Unflagged Items Cleanup Preview ({ambiguousCandidates.length})
                  </h2>
                  <p className="text-xs text-[var(--text-secondary)]">
                    These existing items match legacy reference URLs but lack demo provenance tags. Review carefully and confirm if you wish to delete them.
                  </p>
                </div>
              </div>
              <div className="space-y-1.5">
                {ambiguousCandidates.map((cand) => (
                  <div
                    key={cand.id}
                    className="flex items-center justify-between gap-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-2.5 py-1.5 text-xs"
                  >
                    <Checkbox
                      checked={selectedAmbiguousIds.includes(cand.id)}
                      onCheckedChange={(checked) =>
                        setSelectedAmbiguousIds((prev) =>
                          checked ? [...prev, cand.id] : prev.filter((id) => id !== cand.id),
                        )
                      }
                      label={cand.title}
                    />
                    <span className="text-[11px] text-[var(--text-muted)]">{cand.reason}</span>
                  </div>
                ))}
              </div>
              <Button
                size="sm"
                variant="danger"
                disabled={selectedAmbiguousIds.length === 0}
                onClick={() => setConfirmAmbiguousOpen(true)}
              >
                Delete Selected ({selectedAmbiguousIds.length})
              </Button>
            </Card>
          )}

          <Card className="space-y-3">
            <h2 className="text-sm font-semibold flex items-center gap-2">
              <Database className="w-4 h-4 text-[var(--accent-primary)]" />
              Browser Storage Diagnostics
            </h2>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
              <div className="rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] p-3">
                <div className="text-[var(--text-muted)]">
                  Application-Calculated File Binary Size
                </div>
                <div className="font-mono text-base font-semibold mt-0.5">
                  {formatBytes(totalAttachmentBytes)}
                </div>
              </div>
              <div className="rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-subtle)] p-3">
                <div className="text-[var(--text-muted)]">
                  Browser Storage API Estimate (Origin Total)
                </div>
                <div className="font-mono text-base font-semibold mt-0.5">
                  {browserEst.supported && browserEst.usageBytes !== undefined
                    ? `${formatBytes(browserEst.usageBytes)} / ${formatBytes(browserEst.quotaBytes ?? 0)}`
                    : 'Storage estimate API unavailable'}
                </div>
              </div>
            </div>
            <p className="text-xs text-[var(--text-secondary)]">
              Warning: Changing browser profiles, changing dev server origin/port, clearing site data, or browser quota eviction will remove local IndexedDB data. Export a complete ZIP backup regularly.
            </p>
          </Card>

          <Card className="space-y-3">
            <h2 className="text-sm font-semibold">Workspace Reset</h2>
            <p className="text-xs text-[var(--text-secondary)]">
              SiriusOS initializes as a clean empty workspace with no pre-populated content. Use this control only if you want to erase all your stored records and uploaded files on this origin.
            </p>
            <Button
              size="sm"
              variant="danger"
              icon={<Trash2 className="w-3.5 h-3.5" />}
              onClick={() => setConfirmEmptyOpen(true)}
            >
              Clear Entire Workspace
            </Button>
          </Card>
        </TabsContent>

        <TabsContent value="import-export" className="pt-4 space-y-4">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <Card className="space-y-3">
              <h2 className="text-sm font-semibold">Import Data (Non-Destructive Preview)</h2>
              <NativeSelect
                label="Import Format"
                value={importFormat}
                onChange={(e) => {
                  setImportFormat(e.target.value as typeof importFormat);
                  setPreviewRows([]);
                  setImportError(null);
                }}
              >
                <option value="urls">Plain Text / Multi-URL List</option>
                <option value="csv">CSV Resource List (url, title, description)</option>
                <option value="bookmarks">Browser Bookmarks HTML Export</option>
                <option value="markdown">Markdown Notes (.md)</option>
                <option value="json">JSON Resource Export</option>
              </NativeSelect>

              <label className="inline-flex h-8 items-center gap-1.5 rounded-[6px] border border-[var(--border-primary)] bg-[var(--bg-elevated)] px-2.5 text-xs font-medium cursor-pointer w-fit">
                <FileUp className="w-3.5 h-3.5" />
                <span>Load from Local File</span>
                <input
                  type="file"
                  multiple={importFormat === 'markdown'}
                  className="sr-only"
                  onChange={(e) => void handleFileImportRead(e.target.files)}
                />
              </label>

              {(importFormat === 'urls' || importFormat === 'csv' || importFormat === 'bookmarks') && (
                <>
                  <Textarea
                    label="Paste Content"
                    rows={5}
                    mono
                    value={importText}
                    onChange={(e) => setImportText(e.target.value)}
                    placeholder={
                      importFormat === 'csv'
                        ? 'title,url,description\nArticle Title,https://example.com/post,Summary'
                        : 'Paste URLs or HTML bookmarks...'
                    }
                  />
                  <Button size="sm" variant="secondary" onClick={handlePreviewImport}>
                    Validate &amp; Preview Import
                  </Button>
                </>
              )}

              {importError && (
                <div
                  role="alert"
                  className="rounded bg-[var(--status-error-soft)] px-3 py-2 text-xs text-[var(--status-error)]"
                >
                  {importError}
                </div>
              )}

              {importSummary && (
                <div className="rounded bg-[var(--status-success-soft)] px-3 py-2 text-xs text-[var(--status-success)]">
                  {importSummary}
                </div>
              )}

              {previewRows.length > 0 && (
                <div className="space-y-2 border-t border-[var(--border-subtle)] pt-3">
                  <div className="text-xs font-semibold">
                    Import Preview ({previewRows.length} rows)
                  </div>
                  <div className="max-h-48 overflow-y-auto space-y-1 text-xs">
                    {previewRows.map((row, idx) => (
                      <div
                        key={idx}
                        className="flex items-center justify-between gap-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-2 py-1"
                      >
                        <span className="truncate">{row.title}</span>
                        {row.error ? (
                          <Badge variant="error">{row.error}</Badge>
                        ) : row.duplicateOfExistingId ? (
                          <Badge variant="warning">Duplicate (skipped)</Badge>
                        ) : (
                          <Badge variant="success">Ready</Badge>
                        )}
                      </div>
                    ))}
                  </div>
                  <Button size="sm" variant="primary" onClick={() => void handleExecuteResourceImport()}>
                    Import Valid New Records
                  </Button>
                </div>
              )}
            </Card>

            <Card className="space-y-3">
              <h2 className="text-sm font-semibold">Portable Metadata Exports</h2>
              <p className="text-xs text-[var(--text-secondary)]">
                Export structured JSON metadata (excludes binary uploaded files; use ZIP Backup for complete archival).
              </p>
              <Button
                size="sm"
                variant="secondary"
                icon={<Download className="w-3.5 h-3.5" />}
                onClick={() =>
                  triggerTextDownload(
                    `siriusos-metadata-${new Date().toISOString().slice(0, 10)}.json`,
                    JSON.stringify(
                      {
                        exportedAt: new Date().toISOString(),
                        note: 'Metadata-only JSON export. Binary files are excluded; use .zip backup for full restoration.',
                        snapshot,
                      },
                      null,
                      2,
                    ),
                    'application/json;charset=utf-8',
                  )
                }
              >
                Export Metadata-Only JSON
              </Button>
            </Card>
          </div>
        </TabsContent>

        <TabsContent value="backup" className="pt-4 space-y-4">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <Card className="space-y-3">
              <h2 className="text-sm font-semibold">Export Complete Workspace Backup (.zip)</h2>
              <p className="text-xs text-[var(--text-secondary)]">
                Generates a portable ZIP archive containing <code className="font-mono">manifest.json</code>, all structured records with stable UUIDs, relationships, preferences, and all binary file blobs from IndexedDB.
              </p>
              <Button
                size="sm"
                variant="primary"
                icon={<Download className="w-3.5 h-3.5" />}
                onClick={() => void handleExportZip()}
              >
                Download Full Backup (.zip)
              </Button>
            </Card>

            <Card className="space-y-3">
              <h2 className="text-sm font-semibold">Restore from Backup Archive (.zip)</h2>
              <label className="inline-flex h-8.5 items-center gap-1.5 rounded-[6px] border border-[var(--border-primary)] bg-[var(--bg-elevated)] px-3 text-xs font-medium cursor-pointer w-fit">
                <ArchiveRestore className="w-4 h-4 text-[var(--accent-primary)]" />
                <span>Select .zip Backup File</span>
                <input
                  type="file"
                  accept=".zip,application/zip"
                  className="sr-only"
                  onChange={(e) => void handleSelectBackupZip(e.target.files)}
                />
              </label>

              {backupError && (
                <div
                  role="alert"
                  className="rounded bg-[var(--status-error-soft)] px-3 py-2 text-xs text-[var(--status-error)]"
                >
                  {backupError}
                </div>
              )}

              {parsedBackup && (
                <div className="rounded-[8px] border border-[var(--accent-border)] bg-[var(--bg-subtle)] p-3 space-y-2.5 text-xs">
                  <div className="font-semibold text-[var(--accent-primary)]">
                    Valid SiriusOS Backup Archive (Format v{parsedBackup.manifest.formatVersion})
                  </div>
                  <div className="grid grid-cols-2 gap-1 font-mono text-[11px] text-[var(--text-secondary)]">
                    <div>Resources: {parsedBackup.workspace.resources.length}</div>
                    <div>Notes: {parsedBackup.workspace.notes.length}</div>
                    <div>Tasks: {parsedBackup.workspace.tasks.length}</div>
                    <div>Projects: {parsedBackup.workspace.projects.length}</div>
                    <div>Collections: {parsedBackup.workspace.collections.length}</div>
                    <div>Binary Files: {parsedBackup.blobs.size}</div>
                  </div>
                  <NativeSelect
                    label="Restore Strategy"
                    value={restoreMode}
                    onChange={(e) => setRestoreMode(e.target.value as RestoreMode)}
                  >
                    <option value="replace">Replace entire workspace with backup</option>
                    <option value="merge">Merge into existing workspace (skip duplicates)</option>
                  </NativeSelect>
                  <Button
                    size="sm"
                    variant="primary"
                    onClick={() => setConfirmRestoreOpen(true)}
                  >
                    Confirm &amp; Restore Backup
                  </Button>
                </div>
              )}
            </Card>
          </div>
        </TabsContent>
      </Tabs>

      <ConfirmDialog
        open={confirmRestoreOpen}
        onOpenChange={setConfirmRestoreOpen}
        title={
          restoreMode === 'replace'
            ? 'Replace workspace with backup archive?'
            : 'Merge backup archive into workspace?'
        }
        description={
          restoreMode === 'replace'
            ? 'This will overwrite your current local records and files with the contents of the selected backup archive.'
            : 'Existing records will be preserved; new records and files from the backup will be added.'
        }
        confirmLabel="Execute Restore"
        variant={restoreMode === 'replace' ? 'danger' : 'primary'}
        onConfirm={async () => {
          if (!parsedBackup) return;
          const res = await restoreArchive.mutateAsync({ parsed: parsedBackup, mode: restoreMode });
          pushToast({
            title: `Restored ${res.restoredRecords} records & ${res.restoredFiles} files`,
            description:
              res.skippedDuplicates > 0
                ? `Skipped ${res.skippedDuplicates} duplicate entries.`
                : undefined,
            variant: 'success',
          });
          setParsedBackup(null);
        }}
      />

      <ConfirmDialog
        open={confirmEmptyOpen}
        onOpenChange={setConfirmEmptyOpen}
        title="Clear entire workspace?"
        description="This permanently deletes all stored records and uploaded files in this browser origin and resets to an empty workspace."
        confirmLabel="Clear Everything"
        onConfirm={() => clearWorkspace.mutate()}
      />

      <ConfirmDialog
        open={confirmAmbiguousOpen}
        onOpenChange={setConfirmAmbiguousOpen}
        title={`Delete ${selectedAmbiguousIds.length} unflagged item(s)?`}
        description="You confirmed removing the selected unflagged records from your workspace."
        confirmLabel="Delete Selected"
        onConfirm={async () => {
          await removeAmbiguous.mutateAsync(selectedAmbiguousIds);
          setSelectedAmbiguousIds([]);
        }}
      />

      <div className="flex items-center gap-2 text-[11px] text-[var(--text-muted)] pt-1">
        <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
        <span>
          Phase 1 Backup Manifest v1 records UUIDs and schemaVersion to support future PostgreSQL migration.
        </span>
      </div>
    </div>
  );
}

function StatCard({ label, value }: { label: string; value: number | string }) {
  return (
    <Card padding="sm">
      <div className="text-[11px] text-[var(--text-muted)]">{label}</div>
      <div className="mt-0.5 text-lg font-semibold font-mono text-[var(--text-primary)]">
        {value}
      </div>
    </Card>
  );
}
