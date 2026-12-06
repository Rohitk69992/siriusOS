import { describe, expect, it } from 'vitest';
import type { Task } from '@/types/domain';
import { computeNextOccurrenceDate, evaluateRecurringTasks } from '@/utils/recurrence';

describe('Task recurrence calculations', () => {
  it('computes daily, weekly, and monthly next occurrence dates', () => {
    expect(
      computeNextOccurrenceDate('2026-12-06', { frequency: 'daily', interval: 2 }),
    ).toBe('2026-12-08');

    expect(
      computeNextOccurrenceDate('2026-12-06', { frequency: 'weekly', interval: 1 }),
    ).toBe('2026-12-13');

    // 2026-12-06 is Sunday (0); daysOfWeek [1, 4] -> Monday 2026-12-07
    expect(
      computeNextOccurrenceDate('2026-12-06', {
        frequency: 'weekly',
        interval: 1,
        daysOfWeek: [1, 4],
      }),
    ).toBe('2026-12-07');

    expect(
      computeNextOccurrenceDate('2026-01-31', { frequency: 'monthly', interval: 1 }),
    ).toBe('2026-02-28');
  });

  it('deterministically generates due recurring task instances without duplication', () => {
    const baseTask: Task = {
      id: 't-rec-1',
      title: 'Daily revision check',
      description: '',
      status: 'done',
      priority: 'medium',
      dueDate: '2026-12-04',
      scheduledDate: '2026-12-04',
      subtasks: [{ id: 's1', title: 'Check card', completed: true }],
      dependencyIds: [],
      projectId: null,
      goalId: null,
      learningTopicId: null,
      resourceIds: [],
      noteIds: [],
      tagIds: [],
      recurrence: { frequency: 'daily', interval: 1, lastGeneratedDate: '2026-12-04' },
      pinnedToday: false,
      sortOrder: 0,
      createdAt: '2026-12-04T08:00:00.000Z',
      updatedAt: '2026-12-04T09:00:00.000Z',
    };

    const res = evaluateRecurringTasks([baseTask], '2026-12-06');
    expect(res.newTasks.map((t) => t.dueDate)).toEqual(['2026-12-05', '2026-12-06']);
    expect(res.newTasks[0].subtasks[0].completed).toBe(false);
    expect(res.newTasks[0].recurrence).toBeNull();
    expect(res.templatePatches[0].lastGeneratedDate).toBe('2026-12-06');
  });
});
