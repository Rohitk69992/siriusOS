import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useLocation } from 'react-router-dom';
import { useAuthStore } from '@/stores/useAuthStore';
import { serverSnapshot } from '@/services/serverWorkspace';
import { serverMode, workspaceService } from '@/services/workspace';
import { useUIStore } from '@/stores/useUIStore';
import type { WorkspacePreferences } from '@/types/settings';

export const QUERY_KEYS = {
  snapshot: ['workspace', 'snapshot'] as const,
  preferences: ['workspace', 'preferences'] as const,
};

export function useWorkspaceSnapshot() {
  const { pathname } = useLocation();
  const cleanPath = pathname.replace(/\/$/, '') || '/';
  const scope = cleanPath.startsWith('/knowledge/notes/')
    ? '/knowledge/notes'
    : cleanPath.replace(/^(\/knowledge\/vault|\/execution\/projects)\/.+$/, '$1/detail');
  const unlocked = useAuthStore(s => s.unlocked);
  return useQuery({
    enabled: !serverMode || unlocked,
    retry: serverMode ? false : 1,
    queryKey: serverMode ? [...QUERY_KEYS.snapshot, scope] : QUERY_KEYS.snapshot,
    gcTime: serverMode ? 0 : undefined,
    queryFn: ({signal}) => serverMode ? serverSnapshot(signal, scope) : workspaceService.getSnapshot(),
    staleTime: 30_000,
  });
}

export function useWorkspacePreferences() {
  const unlocked = useAuthStore(s => s.unlocked);
  return useQuery({
    enabled: !serverMode || unlocked,
    retry: serverMode ? false : 1,
    queryKey: QUERY_KEYS.preferences,
    queryFn: () => workspaceService.getPreferences(),
    staleTime: 60_000,
  });
}

export function useWorkspaceMutation<TArgs, TResult>(
  mutationFn: (args: TArgs) => Promise<TResult>,
  options?: {
    invalidatePreferences?: boolean;
    successToast?: string;
  },
) {
  const queryClient = useQueryClient();
  const setSaveIndicator = useUIStore((s) => s.setSaveIndicator);
  const pushToast = useUIStore((s) => s.pushToast);

  return useMutation({
    mutationFn: async (args: TArgs) => {
      setSaveIndicator('saving');
      return mutationFn(args);
    },
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: QUERY_KEYS.snapshot }),
        ...(serverMode ? [queryClient.invalidateQueries({ queryKey: ['server'] })] : []),
        ...(options?.invalidatePreferences
          ? [queryClient.invalidateQueries({ queryKey: QUERY_KEYS.preferences })]
          : []),
      ]);
      setSaveIndicator('saved');
      if (options?.successToast) {
        pushToast({ title: options.successToast, variant: 'success' });
      }
    },
    onError: (err) => {
      setSaveIndicator('error');
      pushToast({
        title: 'Operation failed',
        description: err instanceof Error ? err.message : 'Unable to save changes locally.',
        variant: 'error',
      });
    },
  });
}

export function useUpdatePreferences() {
  const queryClient = useQueryClient();
  const pushToast = useUIStore((s) => s.pushToast);

  return useMutation({
    mutationFn: (patch: Partial<WorkspacePreferences>) =>
      workspaceService.updatePreferences(patch),
    onSuccess: (next) => {
      queryClient.setQueryData(QUERY_KEYS.preferences, next);
      try {
        localStorage.setItem('siriusos.theme', next.theme);
      } catch {
        // Ignore storage restrictions
      }
    },
    onError: (err) => {
      pushToast({
        title: 'Failed to save preferences',
        description: err instanceof Error ? err.message : 'Storage error',
        variant: 'error',
      });
    },
  });
}
