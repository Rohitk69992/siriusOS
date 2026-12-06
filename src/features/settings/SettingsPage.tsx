import { useEffect, useState } from 'react';
import { Keyboard, Lock, Monitor, Moon, RotateCcw, Settings as SettingsIcon, ShieldAlert, Sun } from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';
import { Input, NativeSelect } from '@/components/ui/Input';
import { Switch, Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/Primitives';
import {
  useUpdatePreferences,
  useWorkspacePreferences,
  useWorkspaceSnapshot,
} from '@/hooks/useWorkspaceData';
import { DEFAULT_SHORTCUTS } from '@/storage/migrations';
import { useUIStore } from '@/stores/useUIStore';
import type { DateFormatOption, DensityMode, ResourceViewMode, TextScale, ThemeMode } from '@/types/settings';
import { detectShortcutConflict, RESERVED_BROWSER_SHORTCUTS } from '@/utils/validation';

const SHORTCUT_LABELS: Record<string, string> = {
  commandPalette: 'Global Search / Command Palette',
  quickCapture: 'Quick Capture Modal',
  toggleInspector: 'Toggle Right Inspector',
  toggleSidebar: 'Toggle Left Sidebar',
  newNote: 'New Note',
  newTask: 'New Task',
  focusMode: 'Open Focus Sessions',
};

export function SettingsPage({ defaultTab = 'appearance' }: { defaultTab?: string }) {
  const { data: prefs } = useWorkspacePreferences();
  const { data: snapshot } = useWorkspaceSnapshot();
  const updatePrefs = useUpdatePreferences();
  const pushToast = useUIStore((s) => s.pushToast);

  const [tab, setTab] = useState(defaultTab);
  const [ownerName, setOwnerName] = useState('');
  const [timezone, setTimezone] = useState('Asia/Kolkata');
  const [intervalsDraft, setIntervalsDraft] = useState('1, 3, 7, 14, 30');
  const [shortcutError, setShortcutError] = useState<string | null>(null);

  useEffect(() => {
    setTab(defaultTab);
  }, [defaultTab]);

  useEffect(() => {
    if (!prefs) return;
    setOwnerName(prefs.ownerName);
    setTimezone(prefs.timezone);
    setIntervalsDraft(prefs.revisionIntervalsDays.join(', '));
  }, [prefs]);

  if (!prefs) return null;

  const collections = (snapshot?.collections ?? []).filter((c) => !c.deletedAt);

  const handleShortcutChange = (actionKey: string, nextCombo: string) => {
    setShortcutError(null);
    const clean = nextCombo.trim().toLowerCase();
    if (RESERVED_BROWSER_SHORTCUTS.has(clean)) {
      setShortcutError(`"${clean}" is typically reserved by browsers and cannot be reliably overridden.`);
      return;
    }
    const conflict = detectShortcutConflict(prefs.shortcuts, actionKey, clean);
    if (conflict) {
      setShortcutError(`Conflict: "${clean}" is already assigned to "${SHORTCUT_LABELS[conflict] ?? conflict}".`);
      return;
    }
    updatePrefs.mutate({
      shortcuts: { ...prefs.shortcuts, [actionKey]: clean },
    });
  };

  return (
    <div className="space-y-5">
      <div className="border-b border-[var(--border-subtle)] pb-3">
        <h1 className="text-[24px] font-semibold text-[var(--text-primary)] flex items-center gap-2">
          <SettingsIcon className="w-5 h-5 text-[var(--accent-primary)]" />
          Settings
        </h1>
        <p className="text-xs text-[var(--text-secondary)]">
          Configure appearance, workspace defaults, keyboard shortcuts, and inspect Phase 2 security design preview.
        </p>
      </div>

      <Tabs value={tab} onValueChange={setTab}>
        <TabsList>
          <TabsTrigger value="appearance">Appearance</TabsTrigger>
          <TabsTrigger value="workspace">Workspace Preferences</TabsTrigger>
          <TabsTrigger value="shortcuts">Keyboard Shortcuts</TabsTrigger>
          <TabsTrigger value="security">Security Preview</TabsTrigger>
        </TabsList>

        <TabsContent value="appearance" className="pt-4 space-y-4">
          <Card className="space-y-4">
            <div>
              <h2 className="text-sm font-semibold text-[var(--text-primary)]">Theme Mode</h2>
              <p className="text-xs text-[var(--text-muted)]">
                Switch between Midnight Dark, Light, or your operating system preference.
              </p>
              <div className="mt-3 grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                {(
                  [
                    { id: 'dark', label: 'Midnight Dark', icon: <Moon className="w-4 h-4" /> },
                    { id: 'light', label: 'Light Mode', icon: <Sun className="w-4 h-4" /> },
                    { id: 'system', label: 'System Preference', icon: <Monitor className="w-4 h-4" /> },
                  ] as const
                ).map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => updatePrefs.mutate({ theme: item.id as ThemeMode })}
                    className={`flex items-center gap-2.5 rounded-[8px] border p-3 text-left text-xs font-medium cursor-pointer transition-colors ${
                      prefs.theme === item.id
                        ? 'border-[var(--accent-primary)] bg-[var(--accent-soft)] text-[var(--text-primary)]'
                        : 'border-[var(--border-primary)] bg-[var(--bg-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                    }`}
                  >
                    <span className="text-[var(--accent-primary)]">{item.icon}</span>
                    <span>{item.label}</span>
                  </button>
                ))}
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 border-t border-[var(--border-subtle)] pt-4">
              <NativeSelect
                label="Interface Density"
                value={prefs.density}
                onChange={(e) => updatePrefs.mutate({ density: e.target.value as DensityMode })}
              >
                <option value="compact">Compact</option>
                <option value="default">Default</option>
                <option value="comfortable">Comfortable</option>
              </NativeSelect>

              <NativeSelect
                label="Text Scaling"
                value={prefs.textScale}
                onChange={(e) => updatePrefs.mutate({ textScale: e.target.value as TextScale })}
              >
                <option value="sm">Small (93%)</option>
                <option value="md">Standard (100%)</option>
                <option value="lg">Large (108%)</option>
              </NativeSelect>
            </div>

            <div className="flex flex-col gap-3 border-t border-[var(--border-subtle)] pt-4">
              <Switch
                id="reduced-motion-switch"
                checked={prefs.reducedMotion}
                onCheckedChange={(checked) => updatePrefs.mutate({ reducedMotion: checked })}
                label="Reduce animations and transitions"
              />
              <Switch
                id="compact-sidebar-switch"
                checked={prefs.sidebarCompact}
                onCheckedChange={(checked) => updatePrefs.mutate({ sidebarCompact: checked })}
                label="Use compact icon-only desktop sidebar"
              />
            </div>
          </Card>
        </TabsContent>

        <TabsContent value="workspace" className="pt-4 space-y-4">
          <Card className="space-y-4">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <Input
                label="Owner Display Name"
                placeholder="Optional display name for Home greeting"
                value={ownerName}
                onChange={(e) => setOwnerName(e.target.value)}
              />
              <NativeSelect
                label="Timezone"
                value={timezone}
                onChange={(e) => setTimezone(e.target.value)}
              >
                <option value="Asia/Kolkata">Asia/Kolkata (IST)</option>
                <option value="UTC">UTC</option>
                <option value="America/New_York">America/New_York</option>
                <option value="America/Los_Angeles">America/Los_Angeles</option>
                <option value="Europe/London">Europe/London</option>
              </NativeSelect>

              <NativeSelect
                label="Date Display Format"
                value={prefs.dateFormat}
                onChange={(e) =>
                  updatePrefs.mutate({ dateFormat: e.target.value as DateFormatOption })
                }
              >
                <option value="DD MMM YYYY">06 Dec 2026</option>
                <option value="YYYY-MM-DD">2026-12-06</option>
                <option value="MMM D, YYYY">Dec 6, 2026</option>
              </NativeSelect>

              <NativeSelect
                label="Default Knowledge Vault View"
                value={prefs.defaultResourceView}
                onChange={(e) =>
                  updatePrefs.mutate({
                    defaultResourceView: e.target.value as ResourceViewMode,
                  })
                }
              >
                <option value="list">Compact List</option>
                <option value="table">Table</option>
                <option value="gallery">Gallery</option>
                <option value="kanban">Kanban Board</option>
              </NativeSelect>

              <NativeSelect
                label="Default Capture Collection"
                value={prefs.defaultCollectionId ?? ''}
                onChange={(e) =>
                  updatePrefs.mutate({ defaultCollectionId: e.target.value || null })
                }
              >
                <option value="">Unassigned</option>
                {collections.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </NativeSelect>

              <Input
                label="Spaced Revision Intervals (days)"
                mono
                value={intervalsDraft}
                onChange={(e) => setIntervalsDraft(e.target.value)}
                hint="Comma-separated integers, e.g. 1, 3, 7, 14, 30"
              />
            </div>

            <div className="flex justify-end pt-2">
              <Button
                variant="primary"
                size="sm"
                onClick={() => {
                  const parsedIntervals = intervalsDraft
                    .split(',')
                    .map((n) => Math.max(1, Number(n.trim())))
                    .filter((n) => Number.isFinite(n));
                  updatePrefs.mutate({
                    ownerName: ownerName.trim(),
                    timezone,
                    revisionIntervalsDays:
                      parsedIntervals.length > 0 ? parsedIntervals : [1, 3, 7, 14, 30],
                  });
                  pushToast({ title: 'Workspace preferences saved', variant: 'success' });
                }}
              >
                Save Preferences
              </Button>
            </div>
          </Card>
        </TabsContent>

        <TabsContent value="shortcuts" className="pt-4 space-y-4">
          <Card className="space-y-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 text-sm font-semibold">
                <Keyboard className="w-4 h-4 text-[var(--accent-primary)]" />
                Keyboard Shortcuts
              </div>
              <Button
                size="xs"
                variant="ghost"
                icon={<RotateCcw className="w-3.5 h-3.5" />}
                onClick={() => {
                  setShortcutError(null);
                  updatePrefs.mutate({ shortcuts: { ...DEFAULT_SHORTCUTS } });
                }}
              >
                Restore Defaults
              </Button>
            </div>

            {shortcutError && (
              <div role="alert" className="rounded bg-[var(--status-error-soft)] px-3 py-2 text-xs text-[var(--status-error)]">
                {shortcutError}
              </div>
            )}

            <div className="divide-y divide-[var(--border-subtle)]">
              {Object.entries(prefs.shortcuts).map(([action, combo]) => (
                <div
                  key={action}
                  className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 py-2.5 text-xs"
                >
                  <span className="font-medium text-[var(--text-primary)]">
                    {SHORTCUT_LABELS[action] ?? action}
                  </span>
                  <input
                    type="text"
                    aria-label={`Shortcut for ${SHORTCUT_LABELS[action] ?? action}`}
                    value={combo}
                    onChange={(e) => handleShortcutChange(action, e.target.value)}
                    className="h-7 w-40 rounded border border-[var(--border-primary)] bg-[var(--bg-app)] px-2 font-mono text-xs text-[var(--text-primary)]"
                  />
                </div>
              ))}
            </div>

            <p className="text-[11px] text-[var(--text-muted)]">
              Note: Browser-reserved combinations (e.g., Ctrl+W, Ctrl+T, Ctrl+N, Ctrl+R) cannot be overridden reliably.
            </p>
          </Card>
        </TabsContent>

        <TabsContent value="security" className="pt-4 space-y-4">
          <div className="rounded-[8px] border border-[var(--accent-border)] bg-[var(--accent-soft)] p-3 text-xs space-y-1">
            <div className="flex items-center gap-1.5 font-semibold text-[var(--accent-primary)]">
              <ShieldAlert className="w-4 h-4" />
              Design Preview Only — Awaiting Phase 2 FastAPI + Argon2id Backend
            </div>
            <p className="text-[var(--text-secondary)]">
              These owner-only security panels illustrate the planned Phase 2 controls. No real passwords are stored and no security logs are fabricated in Phase 1.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <Card className="space-y-3 opacity-85">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold flex items-center gap-1.5">
                  <Lock className="w-4 h-4 text-[var(--accent-primary)]" />
                  Owner Password (Argon2id)
                </h2>
                <Badge variant="warning">Backend Pending</Badge>
              </div>
              <Input label="Current Passcode" type="password" disabled placeholder="••••••••" />
              <Input label="New Passcode" type="password" disabled placeholder="••••••••" />
              <Button size="sm" variant="secondary" disabled>
                Update Password (Phase 2)
              </Button>
            </Card>

            <Card className="space-y-3 opacity-85">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold">Active Sessions &amp; Devices</h2>
                <Badge variant="warning">Backend Pending</Badge>
              </div>
              <p className="text-xs text-[var(--text-secondary)]">
                In Phase 2, signed HTTP-only sessions, trusted devices, and login attempt audit trails will appear here from PostgreSQL.
              </p>
              <Button size="sm" variant="secondary" disabled>
                Revoke Other Sessions (Phase 2)
              </Button>
            </Card>

            <Card className="md:col-span-2 space-y-2 opacity-85">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold">Login History</h2>
                <Badge variant="warning">Backend Pending</Badge>
              </div>
              <p className="text-xs text-[var(--text-muted)]">
                No server authentication logs exist in Phase 1. Prototype unlock state is stored transiently in browser sessionStorage.
              </p>
            </Card>
          </div>
        </TabsContent>
      </Tabs>
    </div>
  );
}
