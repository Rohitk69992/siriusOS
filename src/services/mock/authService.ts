/**
 * Phase 1 Simulated Owner Authentication Service.
 * Uses a non-sensitive demonstration credential for UI/routing evaluation only.
 * Real Argon2id authentication and server sessions are deferred to Phase 2.
 */
export const DEMO_ACCESS_PASSCODE = 'sirius-demo';
const SESSION_UNLOCK_KEY = 'siriusos.prototype_unlocked';

export interface AuthVerificationResult {
  success: boolean;
  error?: string;
}

export async function verifyDemoPassword(input: string): Promise<AuthVerificationResult> {
  await new Promise((resolve) => setTimeout(resolve, 160));
  if (!input.trim()) {
    return {
      success: false,
      error: 'Enter the demonstration passcode to unlock the workspace.',
    };
  }
  if (input.trim() !== DEMO_ACCESS_PASSCODE) {
    return {
      success: false,
      error: `Invalid passcode. Use the documented Phase 1 demo credential: "${DEMO_ACCESS_PASSCODE}".`,
    };
  }
  try {
    sessionStorage.setItem(SESSION_UNLOCK_KEY, '1');
  } catch {
    // Ignore storage unavailability in restricted contexts
  }
  return { success: true };
}

export function isPrototypeSessionUnlocked(): boolean {
  try {
    return sessionStorage.getItem(SESSION_UNLOCK_KEY) === '1';
  } catch {
    return false;
  }
}

export function lockPrototypeSession(): void {
  try {
    sessionStorage.removeItem(SESSION_UNLOCK_KEY);
  } catch {
    // Ignore storage unavailability
  }
}
