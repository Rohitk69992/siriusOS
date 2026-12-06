import { create } from 'zustand';

interface PersistedTimerState {
  active: boolean;
  paused: boolean;
  phase: 'focus' | 'break';
  title: string;
  focusDurationMinutes: number;
  breakDurationMinutes: number;
  startedAtMs: number | null;
  accumulatedElapsedMs: number;
  taskId: string | null;
  topicId: string | null;
}

const TIMER_STORAGE_KEY = 'siriusos.active_focus_timer';

function loadInitialTimer(): PersistedTimerState {
  try {
    const raw = localStorage.getItem(TIMER_STORAGE_KEY);
    if (raw) {
      return JSON.parse(raw) as PersistedTimerState;
    }
  } catch {
    // Ignore invalid storage
  }
  return {
    active: false,
    paused: false,
    phase: 'focus',
    title: 'Deep Focus Session',
    focusDurationMinutes: 25,
    breakDurationMinutes: 5,
    startedAtMs: null,
    accumulatedElapsedMs: 0,
    taskId: null,
    topicId: null,
  };
}

function persistTimer(state: PersistedTimerState): void {
  try {
    localStorage.setItem(TIMER_STORAGE_KEY, JSON.stringify(state));
  } catch {
    // Ignore storage failure
  }
}

interface FocusStore extends PersistedTimerState {
  configure: (opts: {
    title?: string;
    focusDurationMinutes?: number;
    breakDurationMinutes?: number;
    taskId?: string | null;
    topicId?: string | null;
  }) => void;
  start: () => void;
  pause: () => void;
  resume: () => void;
  reset: () => void;
  switchPhase: (phase: 'focus' | 'break') => void;
  getElapsedSeconds: (nowMs?: number) => number;
  getRemainingSeconds: (nowMs?: number) => number;
}

export const useFocusStore = create<FocusStore>((set, get) => ({
  ...loadInitialTimer(),

  configure: (opts) =>
    set((s) => {
      const next: PersistedTimerState = {
        active: s.active,
        paused: s.paused,
        phase: s.phase,
        title: opts.title ?? s.title,
        focusDurationMinutes: opts.focusDurationMinutes ?? s.focusDurationMinutes,
        breakDurationMinutes: opts.breakDurationMinutes ?? s.breakDurationMinutes,
        startedAtMs: s.startedAtMs,
        accumulatedElapsedMs: s.accumulatedElapsedMs,
        taskId: opts.taskId !== undefined ? opts.taskId : s.taskId,
        topicId: opts.topicId !== undefined ? opts.topicId : s.topicId,
      };
      persistTimer(next);
      return next;
    }),

  start: () =>
    set((s) => {
      const next: PersistedTimerState = {
        active: true,
        paused: false,
        phase: s.phase,
        title: s.title,
        focusDurationMinutes: s.focusDurationMinutes,
        breakDurationMinutes: s.breakDurationMinutes,
        startedAtMs: Date.now(),
        accumulatedElapsedMs: 0,
        taskId: s.taskId,
        topicId: s.topicId,
      };
      persistTimer(next);
      return next;
    }),

  pause: () =>
    set((s) => {
      if (!s.active || s.paused) return s;
      const delta = s.startedAtMs ? Math.max(0, Date.now() - s.startedAtMs) : 0;
      const next: PersistedTimerState = {
        active: true,
        paused: true,
        phase: s.phase,
        title: s.title,
        focusDurationMinutes: s.focusDurationMinutes,
        breakDurationMinutes: s.breakDurationMinutes,
        startedAtMs: null,
        accumulatedElapsedMs: s.accumulatedElapsedMs + delta,
        taskId: s.taskId,
        topicId: s.topicId,
      };
      persistTimer(next);
      return next;
    }),

  resume: () =>
    set((s) => {
      if (!s.active || !s.paused) return s;
      const next: PersistedTimerState = {
        active: true,
        paused: false,
        phase: s.phase,
        title: s.title,
        focusDurationMinutes: s.focusDurationMinutes,
        breakDurationMinutes: s.breakDurationMinutes,
        startedAtMs: Date.now(),
        accumulatedElapsedMs: s.accumulatedElapsedMs,
        taskId: s.taskId,
        topicId: s.topicId,
      };
      persistTimer(next);
      return next;
    }),

  reset: () =>
    set((s) => {
      const next: PersistedTimerState = {
        active: false,
        paused: false,
        phase: 'focus',
        title: s.title,
        focusDurationMinutes: s.focusDurationMinutes,
        breakDurationMinutes: s.breakDurationMinutes,
        startedAtMs: null,
        accumulatedElapsedMs: 0,
        taskId: s.taskId,
        topicId: s.topicId,
      };
      persistTimer(next);
      return next;
    }),

  switchPhase: (phase) =>
    set((s) => {
      const next: PersistedTimerState = {
        active: true,
        paused: false,
        phase,
        title: s.title,
        focusDurationMinutes: s.focusDurationMinutes,
        breakDurationMinutes: s.breakDurationMinutes,
        startedAtMs: Date.now(),
        accumulatedElapsedMs: 0,
        taskId: s.taskId,
        topicId: s.topicId,
      };
      persistTimer(next);
      return next;
    }),

  getElapsedSeconds: (nowMs = Date.now()) => {
    const s = get();
    const runningDelta = s.active && !s.paused && s.startedAtMs ? Math.max(0, nowMs - s.startedAtMs) : 0;
    return Math.floor((s.accumulatedElapsedMs + runningDelta) / 1000);
  },

  getRemainingSeconds: (nowMs = Date.now()) => {
    const s = get();
    const targetSecs =
      (s.phase === 'focus' ? s.focusDurationMinutes : s.breakDurationMinutes) * 60;
    return Math.max(0, targetSecs - get().getElapsedSeconds(nowMs));
  },
}));
