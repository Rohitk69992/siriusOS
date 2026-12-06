import { useEffect, useState } from 'react';
import { Keyboard, Lock, Monitor, Moon, RotateCcw, ShieldAlert, Sun } from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Input, NativeSelect } from '@/components/ui/Input';
import { Switch, Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/Primitives';
import { PageHeader, SectionDivider } from '@/components/ui/WorkspacePrimitives';
import { useEffectiveMotion } from '@/hooks/useEffectiveMotion';
import {
  useUpdatePreferences,
  useWorkspacePreferences,
  useWorkspaceSnapshot,
} from '@/hooks/useWorkspaceData';
import { DEFAULT_SHORTCUTS } from '@/storage/migrations';
import { useUIStore } from '@/stores/useUIStore';
import type {
  DateFormatOption,
  DensityMode,
  MotionPreference,
  ResourceViewMode,
  TextScale,
  ThemeMode,
} from '@/types/settings';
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
  const effectiveVisual = useEffectiveMotion();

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
  const motionPref: MotionPreference =
    prefs.motionPreference ?? (prefs.reducedMotion ? 'reduced' : 'full');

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
    <div className="space-y-6 max-w-3xl">
      <PageHeader title="Settings" />

      <Tabs value={tab} onValueChange={setTab}>
        <TabsList>
          <TabsTrigger value="appearance">Appearance</TabsTrigger>
          <TabsTrigger value="workspace">Workspace Preferences</TabsTrigger>
          <TabsTrigger value="shortcuts">Keyboard Shortcuts</TabsTrigger>
          <TabsTrigger value="security">Security Preview</TabsTrigger>
        </TabsList>

        <TabsContent value="appearance" className="pt-6 space-y-6">
          <section className="space-y-3">
            <div>
              <h2 className="text-[13px] font-medium text-[var(--text-primary)]">Theme</h2>
              <p className="text-xs text-[var(--text-muted)]">
                Switch between Midnight Dark, Light Mode, or your system appearance.
              </p>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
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
                  className={`flex items-center gap-2.5 rounded-[7px] border px-3 py-2.5 text-left text-xs font-medium cursor-pointer transition-colors ${
                    prefs.theme === item.id
                      ? 'border-[var(--accent-primary)] bg-[var(--bg-active)] text-[var(--text-primary)]'
                      : 'border-[var(--border-subtle)] bg-transparent text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]'
                  }`}
                >
                  <span className="text-[var(--accent-primary)]">{item.icon}</span>
                  <span>{item.label}</span>
                </button>
              ))}
            </div>
          </section>

          <SectionDivider />

          <section className="grid grid-cols-1 sm:grid-cols-2 gap-4">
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
          </section>

          <SectionDivider />

          <section className="space-y-4">
            <div>
              <h3 className="text-[13px] font-medium text-[var(--text-primary)]">
                Motion &amp; Immersion
              </h3>
              <p className="text-[12px] text-[var(--text-muted)]">
                Control interface transitions, celestial orbital accents, and 3D acceleration.
              </p>
            </div>

            <div className="space-y-2">
              <div className="text-[12px] font-medium text-[var(--text-secondary)]">
                Motion Level
              </div>
              <div className="flex flex-wrap gap-2" role="group" aria-label="Motion Level">
                {(
                  [
                    { value: 'full', label: 'Full Motion' },
                    { value: 'reduced', label: 'Reduced Motion' },
                    { value: 'off', label: 'Motion Off' },
                  ] as { value: MotionPreference; label: string }[]
                ).map((opt) => {
                  const active = motionPref === opt.value;
                  return (
                    <button
                      key={opt.value}
                      type="button"
                      aria-pressed={active}
                      onClick={() =>
                        updatePrefs.mutate({
                          motionPreference: opt.value,
                          reducedMotion: opt.value !== 'full',
                        })
                      }
                      className={`inline-flex items-center justify-center rounded-[7px] border px-3 py-1.5 text-xs font-medium cursor-pointer transition-colors ${
                        active
                          ? 'border-[var(--accent-primary)] bg-[var(--bg-active)] text-[var(--text-primary)]'
                          : 'border-[var(--border-primary)] text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]'
                      }`}
                    >
                      {opt.label}
                    </button>
                  );
                })}
              </div>
              {effectiveVisual.osReduced && motionPref === 'full' ? (
                <p className="text-[11px] text-[var(--text-muted)]">
                  System &ldquo;prefers-reduced-motion&rdquo; is active; transitions are automatically softened.
                </p>
              ) : null}
            </div>

            <div className="flex flex-col gap-3 pt-1">
              <Switch
                id="ambient-effects-switch"
                checked={prefs.ambientEffects ?? true}
                disabled={effectiveVisual.performanceMode || motionPref === 'off'}
                onCheckedChange={(checked) => updatePrefs.mutate({ ambientEffects: checked })}
                label="Ambient celestial & spotlight effects"
              />
              <Switch
                id="interactive-3d-switch"
                checked={prefs.interactive3d ?? true}
                disabled={effectiveVisual.performanceMode || motionPref === 'off'}
                onCheckedChange={(checked) => updatePrefs.mutate({ interactive3d: checked })}
                label="Interactive 3D scenes (Login & Knowledge Graph)"
              />
              <Switch
                id="performance-mode-switch"
                checked={prefs.performanceMode ?? false}
                onCheckedChange={(checked) => updatePrefs.mutate({ performanceMode: checked })}
                label="Performance mode (disable 3D & ambient loops)"
              />
              {effectiveVisual.performanceMode ? (
                <p className="text-[11px] text-[var(--text-muted)]">
                  Performance mode is active: 3D graph mode and celestial particle animations fall back to lightweight static/2D views.
                </p>
              ) : null}
              <Switch
                id="compact-sidebar-switch"
                checked={prefs.sidebarCompact}
                onCheckedChange={(checked) => updatePrefs.mutate({ sidebarCompact: checked })}
                label="Use compact icon-only desktop sidebar"
              />
            </div>
          </section>
        </TabsContent>

        <TabsContent value="workspace" className="pt-6 space-y-6">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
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

          <SectionDivider />

          <div className="flex justify-end">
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
        </TabsContent>

        <TabsContent value="shortcuts" className="pt-6 space-y-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 text-[13px] font-medium text-[var(--text-primary)]">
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

          <div className="divide-y divide-[var(--border-subtle)] border-t border-[var(--border-subtle)]">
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
                  className="h-7 w-40 rounded border border-[var(--border-subtle)] bg-transparent px-2 font-mono text-xs text-[var(--text-primary)] focus:border-[var(--accent-primary)] focus:outline-none"
                />
              </div>
            ))}
          </div>

          <p className="text-[11px] text-[var(--text-muted)]">
            Browser-reserved combinations (such as Ctrl+W, Ctrl+T, Ctrl+N, Ctrl+R) cannot be overridden reliably.
          </p>
        </TabsContent>

        <TabsContent value="security" className="pt-6 space-y-6">
          <div className="rounded-[6px] border border-[var(--accent-border)] bg-[var(--accent-soft)] p-3 text-xs space-y-1">
            <div className="flex items-center gap-1.5 font-medium text-[var(--accent-primary)]">
              <ShieldAlert className="w-4 h-4" />
              Design Preview Only — Awaiting Phase 2 FastAPI + Argon2id Backend
            </div>
            <p className="text-[var(--text-secondary)]">
              These owner-only security panels illustrate planned Phase 2 controls. No real passwords or logs exist in Phase 1.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-8 opacity-85">
            <section className="space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-medium flex items-center gap-1.5">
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
            </section>

            <section className="space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-medium">Active Sessions &amp; Devices</h2>
                <Badge variant="warning">Backend Pending</Badge>
              </div>
              <p className="text-xs text-[var(--text-secondary)]">
                Signed HTTP-only sessions, trusted devices, and login attempt audit trails will appear here in Phase 2.
              </p>
              <Button size="sm" variant="secondary" disabled>
                Revoke Other Sessions (Phase 2)
              </Button>
            </section>

            <section className="md:col-span-2 space-y-2 border-t border-[var(--border-subtle)] pt-4">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-medium">Login History</h2>
                <Badge variant="warning">Backend Pending</Badge>
              </div>
              <p className="text-xs text-[var(--text-muted)]">
                No server authentication logs exist in Phase 1. Prototype unlock state is stored transiently in browser sessionStorage.
              </p>
            </section>
          </div>
        </TabsContent>
      </Tabs>
    </div>
  );
}
