import { useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { useUpdatePreferences, useWorkspacePreferences } from '@/hooks/useWorkspaceData';
import { useUIStore } from '@/stores/useUIStore';

function matchesCombo(e: KeyboardEvent, combo: string): boolean {
  const parts = combo
    .toLowerCase()
    .split('+')
    .map((p) => p.trim())
    .filter(Boolean);
  const key = parts[parts.length - 1];
  const needsCtrl = parts.includes('ctrl') || parts.includes('cmd');
  const needsShift = parts.includes('shift');
  const needsAlt = parts.includes('alt');

  const hasCtrl = e.ctrlKey || e.metaKey;
  if (hasCtrl !== needsCtrl) return false;
  if (e.shiftKey !== needsShift) return false;
  if (e.altKey !== needsAlt) return false;

  return e.key.toLowerCase() === key;
}

export function useGlobalShortcuts(enabled = true): void {
  const navigate = useNavigate();
  const { data: prefs } = useWorkspacePreferences();
  const updatePrefs = useUpdatePreferences();
  const setCommandPaletteOpen = useUIStore((s) => s.setCommandPaletteOpen);
  const setQuickCaptureOpen = useUIStore((s) => s.setQuickCaptureOpen);
  const setInspectorOpen = useUIStore((s) => s.setInspectorOpen);
  const inspectorOpen = useUIStore((s) => s.inspectorOpen);

  useEffect(() => {
    if (!enabled) return;
    const shortcuts = prefs?.shortcuts ?? {};

    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const isEditingText =
        target &&
        (target.tagName === 'INPUT' ||
          target.tagName === 'TEXTAREA' ||
          target.tagName === 'SELECT' ||
          target.isContentEditable);

      if (matchesCombo(e, shortcuts.commandPalette || 'ctrl+k')) {
        e.preventDefault();
        setCommandPaletteOpen(true);
        return;
      }

      if (matchesCombo(e, shortcuts.quickCapture || 'ctrl+shift+k')) {
        e.preventDefault();
        setQuickCaptureOpen(true);
        return;
      }

      if (isEditingText) return;

      if (matchesCombo(e, shortcuts.toggleInspector || 'ctrl+i')) {
        e.preventDefault();
        setInspectorOpen(!inspectorOpen);
        return;
      }

      if (matchesCombo(e, shortcuts.toggleSidebar || 'ctrl+b')) {
        e.preventDefault();
        if (prefs) {
          updatePrefs.mutate({ sidebarCollapsed: !prefs.sidebarCollapsed });
        }
        return;
      }

      if (matchesCombo(e, shortcuts.newNote || 'alt+n')) {
        e.preventDefault();
        navigate('/knowledge/notes?new=1');
        return;
      }

      if (matchesCombo(e, shortcuts.newTask || 'alt+t')) {
        e.preventDefault();
        navigate('/execution/tasks?new=1');
        return;
      }

      if (matchesCombo(e, shortcuts.focusMode || 'alt+f')) {
        e.preventDefault();
        navigate('/execution/focus');
      }
    };

    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [
    enabled,
    prefs,
    inspectorOpen,
    navigate,
    setCommandPaletteOpen,
    setQuickCaptureOpen,
    setInspectorOpen,
    updatePrefs,
  ]);
}
