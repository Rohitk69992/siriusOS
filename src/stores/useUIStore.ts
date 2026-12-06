import { create } from 'zustand';
import type { EntityType } from '@/types/domain';
import type { ResourceFilters, TaskFilters } from '@/types/settings';

export interface InspectedItem {
  type: EntityType;
  id: string;
}

export interface ToastMessage {
  id: string;
  title: string;
  description?: string;
  variant: 'info' | 'success' | 'warning' | 'error';
  actionLabel?: string;
  onAction?: () => void;
}

interface UIState {
  mobileDrawerOpen: boolean;
  inspectorOpen: boolean;
  inspectedItem: InspectedItem | null;
  commandPaletteOpen: boolean;
  quickCaptureOpen: boolean;
  focusModeFullScreen: boolean;
  recentSearches: string[];
  recentOpened: Array<{ type: EntityType; id: string; title: string; route: string }>;
  toasts: ToastMessage[];
  resourceFilters: ResourceFilters;
  taskFilters: TaskFilters;
  saveIndicator: 'idle' | 'saving' | 'saved' | 'error';

  setMobileDrawerOpen: (open: boolean) => void;
  setInspectorOpen: (open: boolean) => void;
  inspectItem: (item: InspectedItem | null) => void;
  setCommandPaletteOpen: (open: boolean) => void;
  setQuickCaptureOpen: (open: boolean) => void;
  setFocusModeFullScreen: (full: boolean) => void;
  addRecentSearch: (query: string) => void;
  recordRecentOpened: (item: { type: EntityType; id: string; title: string; route: string }) => void;
  pushToast: (toast: Omit<ToastMessage, 'id'>) => string;
  dismissToast: (id: string) => void;
  setResourceFilters: (patch: Partial<ResourceFilters>) => void;
  resetResourceFilters: () => void;
  setTaskFilters: (patch: Partial<TaskFilters>) => void;
  setSaveIndicator: (status: 'idle' | 'saving' | 'saved' | 'error') => void;
}

export const DEFAULT_RESOURCE_FILTERS: ResourceFilters = {
  search: '',
  collectionId: 'all',
  tagId: 'all',
  platform: 'all',
  contentType: 'all',
  priority: 'all',
  status: 'all',
  projectId: 'all',
  favoriteOnly: false,
  dateRange: 'all',
  sortBy: 'updatedAt',
  sortDir: 'desc',
};

export const DEFAULT_TASK_FILTERS: TaskFilters = {
  search: '',
  view: 'all',
  priority: 'all',
  projectId: 'all',
  status: 'all',
  sortBy: 'sortOrder',
  sortDir: 'asc',
};

export const useUIStore = create<UIState>((set) => ({
  mobileDrawerOpen: false,
  inspectorOpen: false,
  inspectedItem: null,
  commandPaletteOpen: false,
  quickCaptureOpen: false,
  focusModeFullScreen: false,
  recentSearches: [],
  recentOpened: [],
  toasts: [],
  resourceFilters: { ...DEFAULT_RESOURCE_FILTERS },
  taskFilters: { ...DEFAULT_TASK_FILTERS },
  saveIndicator: 'idle',

  setMobileDrawerOpen: (open) => set({ mobileDrawerOpen: open }),
  setInspectorOpen: (open) => set({ inspectorOpen: open }),
  inspectItem: (item) =>
    set({
      inspectedItem: item,
      inspectorOpen: item !== null,
    }),
  setCommandPaletteOpen: (open) => set({ commandPaletteOpen: open }),
  setQuickCaptureOpen: (open) => set({ quickCaptureOpen: open }),
  setFocusModeFullScreen: (full) => set({ focusModeFullScreen: full }),
  addRecentSearch: (query) =>
    set((s) => {
      const clean = query.trim();
      if (!clean) return s;
      return {
        recentSearches: [clean, ...s.recentSearches.filter((q) => q !== clean)].slice(0, 8),
      };
    }),
  recordRecentOpened: (item) =>
    set((s) => ({
      recentOpened: [
        item,
        ...s.recentOpened.filter((r) => !(r.type === item.type && r.id === item.id)),
      ].slice(0, 12),
    })),
  pushToast: (toast) => {
    const id = `toast-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    set((s) => ({ toasts: [...s.toasts, { ...toast, id }].slice(-4) }));
    setTimeout(() => {
      set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) }));
    }, 4500);
    return id;
  },
  dismissToast: (id) => set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),
  setResourceFilters: (patch) =>
    set((s) => ({ resourceFilters: { ...s.resourceFilters, ...patch } })),
  resetResourceFilters: () => set({ resourceFilters: { ...DEFAULT_RESOURCE_FILTERS } }),
  setTaskFilters: (patch) => set((s) => ({ taskFilters: { ...s.taskFilters, ...patch } })),
  setSaveIndicator: (status) => set({ saveIndicator: status }),
}));
