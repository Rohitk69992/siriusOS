import { create } from 'zustand';
import {
  isPrototypeSessionUnlocked,
  lockPrototypeSession,
  verifyDemoPassword,
} from '@/services/mock/authService';

interface AuthState {
  unlocked: boolean;
  isVerifying: boolean;
  error: string | null;
  unlock: (passcode: string) => Promise<boolean>;
  logout: () => void;
  clearError: () => void;
}

export const useAuthStore = create<AuthState>((set) => ({
  unlocked: isPrototypeSessionUnlocked(),
  isVerifying: false,
  error: null,
  unlock: async (passcode: string) => {
    set({ isVerifying: true, error: null });
    const res = await verifyDemoPassword(passcode);
    if (res.success) {
      set({ unlocked: true, isVerifying: false, error: null });
      return true;
    }
    set({
      unlocked: false,
      isVerifying: false,
      error: res.error ?? 'Authentication failed.',
    });
    return false;
  },
  logout: () => {
    lockPrototypeSession();
    set({ unlocked: false, error: null });
  },
  clearError: () => set({ error: null }),
}));
