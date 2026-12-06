import { describe, expect, it } from 'vitest';
import {
  addDaysToDateKey,
  addMonthsToDateKey,
  compareDateKeys,
  diffDaysBetweenDateKeys,
  formatDateKey,
  getMonthGridDates,
  isOverdueDateKey,
  parseDateOnly,
} from '@/utils/dates';

describe('Date-only arithmetic and timezone safety', () => {
  it('parses valid calendar dates and rejects invalid ones', () => {
    expect(parseDateOnly('2026-12-06')).toEqual({ year: 2026, month: 12, day: 6 });
    expect(parseDateOnly('2026-02-30')).toBeNull();
    expect(parseDateOnly('invalid')).toBeNull();
  });

  it('performs calendar day and month additions without DST/timezone drift', () => {
    expect(addDaysToDateKey('2026-12-30', 3)).toBe('2027-01-02');
    expect(addDaysToDateKey('2026-03-01', -1)).toBe('2026-02-28');
    expect(addMonthsToDateKey('2026-01-31', 1)).toBe('2026-02-28');
    expect(addMonthsToDateKey('2024-01-31', 1)).toBe('2024-02-29'); // leap year
  });

  it('compares, diffs, and detects overdue dates reliably', () => {
    expect(compareDateKeys('2026-12-05', '2026-12-06')).toBe(-1);
    expect(diffDaysBetweenDateKeys('2026-12-01', '2026-12-06')).toBe(5);
    expect(isOverdueDateKey('2026-12-05', '2026-12-06')).toBe(true);
    expect(isOverdueDateKey('2026-12-06', '2026-12-06')).toBe(false);
    expect(formatDateKey('2026-12-06', 'DD MMM YYYY')).toBe('06 Dec 2026');
    expect(getMonthGridDates(2026, 12)).toHaveLength(42);
  });
});
