import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MotionConfig } from 'motion/react';
import { useUIStore } from '@/stores/useUIStore';
import { useAuthStore } from '@/stores/useAuthStore';
import { serverMode } from '@/services/workspace';
import { useEffect, useState, type ReactNode } from 'react';
import { useEffectiveMotion } from '@/hooks/useEffectiveMotion';
import { useThemeEffect } from '@/hooks/useThemeEffect';
import { MOTION_DURATIONS, MOTION_EASING } from '@/styles/motion';
import { ErrorBoundary } from './ErrorBoundary';

function SiriusMotionBridge({ children }: { children: ReactNode }) {
  useThemeEffect();
  const { mode } = useEffectiveMotion();
  return (
    <MotionConfig
      reducedMotion={mode === 'off' ? 'always' : mode === 'reduced' ? 'always' : 'user'}
      transition={{
        duration: mode === 'off' ? 0 : mode === 'reduced' ? MOTION_DURATIONS.micro : MOTION_DURATIONS.base,
        ease: MOTION_EASING.out,
      }}
    >
      {children}
    </MotionConfig>
  );
}

export function Providers({ children }: { children: ReactNode }) {
  const [queryClient] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            retry: 1,
            refetchOnWindowFocus: false,
          },
        },
      }),
  );

  useEffect(() => useAuthStore.subscribe((state, before) => {
    if (serverMode && (!state.unlocked || state.currentSessionId !== before.currentSessionId)) {
      queryClient.clear();
      useUIStore.setState(useUIStore.getInitialState());
    }
  }), [queryClient]);

  return (
    <ErrorBoundary>
      <QueryClientProvider client={queryClient}>
        <SiriusMotionBridge>{children}</SiriusMotionBridge>
      </QueryClientProvider>
    </ErrorBoundary>
  );
}
