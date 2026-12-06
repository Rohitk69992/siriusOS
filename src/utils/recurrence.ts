import type { RecurrenceConfig, Task } from '@/types/domain';
import {
  addDaysToDateKey,
  addMonthsToDateKey,
  compareDateKeys,
  getDayOfWeekFromDateKey,
} from './dates';
import { generateId } from './uuid';

export function computeNextOccurrenceDate(
  currentDateKey: string,
  config: RecurrenceConfig,
): string {
  const interval = Math.max(1, config.interval || 1);
  if (config.frequency === 'daily') {
    return addDaysToDateKey(currentDateKey, interval);
  }
  if (config.frequency === 'monthly') {
    return addMonthsToDateKey(currentDateKey, interval);
  }

  // Weekly recurrence: if daysOfWeek specified, advance to next matching weekday
  if (config.daysOfWeek && config.daysOfWeek.length > 0) {
    const sorted = Array.from(new Set(config.daysOfWeek)).sort((a, b) => a - b);
    const currentDow = getDayOfWeekFromDateKey(currentDateKey);
    const laterSameWeek = sorted.find((d) => d > currentDow);
    if (laterSameWeek !== undefined) {
      return addDaysToDateKey(currentDateKey, laterSameWeek - currentDow);
    }
    const firstNextCycle = sorted[0];
    const daysToEndOfWeek = 7 - currentDow;
    const extraWeeks = (interval - 1) * 7;
    return addDaysToDateKey(currentDateKey, daysToEndOfWeek + extraWeeks + firstNextCycle);
  }

  return addDaysToDateKey(currentDateKey, interval * 7);
}

/**
 * Deterministically inspects recurring tasks and generates due copies up to `todayKey`.
 * Does not mutate input arrays; returns newly created tasks and updated template patches.
 */
export function evaluateRecurringTasks(
  tasks: Task[],
  todayKey: string,
): {
  newTasks: Task[];
  templatePatches: Array<{ id: string; lastGeneratedDate: string }>;
} {
  const newTasks: Task[] = [];
  const templatePatches: Array<{ id: string; lastGeneratedDate: string }> = [];
  const nowIso = new Date().toISOString();

  for (const task of tasks) {
    if (task.deletedAt || task.archivedAt || !task.recurrence) continue;
    const rec = task.recurrence;
    const anchorDate = rec.lastGeneratedDate ?? task.dueDate ?? task.scheduledDate;
    if (!anchorDate) continue;

    let cursor = anchorDate;
    let lastGenerated = rec.lastGeneratedDate ?? null;
    let safety = 0;

    while (safety < 31) {
      safety += 1;
      const nextDate = computeNextOccurrenceDate(cursor, rec);
      if (compareDateKeys(nextDate, todayKey) > 0) break;
      if (rec.endDate && compareDateKeys(nextDate, rec.endDate) > 0) break;

      const alreadyExists = tasks.some(
        (existing) =>
          !existing.deletedAt &&
          existing.title === task.title &&
          (existing.dueDate === nextDate || existing.scheduledDate === nextDate),
      );

      if (!alreadyExists && task.status === 'done') {
        newTasks.push({
          ...task,
          id: generateId(),
          status: 'todo',
          dueDate: nextDate,
          scheduledDate: nextDate,
          completedAt: null,
          subtasks: task.subtasks.map((s) => ({ ...s, id: generateId(), completed: false })),
          recurrence: null, // Only the parent rule carries recurrence config to avoid exponential duplication
          pinnedToday: false,
          createdAt: nowIso,
          updatedAt: nowIso,
        });
      }

      lastGenerated = nextDate;
      cursor = nextDate;
    }

    if (lastGenerated && lastGenerated !== rec.lastGeneratedDate) {
      templatePatches.push({ id: task.id, lastGeneratedDate: lastGenerated });
    }
  }

  return { newTasks, templatePatches };
}
