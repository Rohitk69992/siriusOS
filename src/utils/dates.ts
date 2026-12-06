import type { DateFormatOption } from '@/types/settings';

export interface DateParts {
  year: number;
  month: number; // 1-12
  day: number; // 1-31
}

const MONTH_SHORT = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

export function getTodayDateKey(timeZone = 'Asia/Kolkata'): string {
  try {
    const parts = new Intl.DateTimeFormat('en-CA', {
      timeZone,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
    }).formatToParts(new Date());
    const y = parts.find((p) => p.type === 'year')?.value;
    const m = parts.find((p) => p.type === 'month')?.value;
    const d = parts.find((p) => p.type === 'day')?.value;
    if (y && m && d) return `${y}-${m}-${d}`;
  } catch {
    // Fallback to local calendar date if an invalid timezone is passed
  }
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, '0');
  const d = String(now.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

export function parseDateOnly(dateKey: string): DateParts | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(dateKey.trim());
  if (!match) return null;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  if (month < 1 || month > 12 || day < 1 || day > 31) return null;
  const check = new Date(Date.UTC(year, month - 1, day));
  if (
    check.getUTCFullYear() !== year ||
    check.getUTCMonth() + 1 !== month ||
    check.getUTCDate() !== day
  ) {
    return null;
  }
  return { year, month, day };
}

export function toDateKey(parts: DateParts): string {
  return `${String(parts.year).padStart(4, '0')}-${String(parts.month).padStart(2, '0')}-${String(parts.day).padStart(2, '0')}`;
}

/**
 * Adds calendar days to a YYYY-MM-DD date-only key without timezone shift.
 */
export function addDaysToDateKey(dateKey: string, deltaDays: number): string {
  const parts = parseDateOnly(dateKey);
  if (!parts) return dateKey;
  const utc = new Date(Date.UTC(parts.year, parts.month - 1, parts.day + deltaDays));
  return toDateKey({
    year: utc.getUTCFullYear(),
    month: utc.getUTCMonth() + 1,
    day: utc.getUTCDate(),
  });
}

export function addMonthsToDateKey(dateKey: string, deltaMonths: number): string {
  const parts = parseDateOnly(dateKey);
  if (!parts) return dateKey;
  const targetMonthIndex = parts.month - 1 + deltaMonths;
  const targetYear = parts.year + Math.floor(targetMonthIndex / 12);
  const normalizedMonth = ((targetMonthIndex % 12) + 12) % 12;
  const daysInTargetMonth = new Date(Date.UTC(targetYear, normalizedMonth + 1, 0)).getUTCDate();
  const clampedDay = Math.min(parts.day, daysInTargetMonth);
  return toDateKey({ year: targetYear, month: normalizedMonth + 1, day: clampedDay });
}

export function getDayOfWeekFromDateKey(dateKey: string): number {
  const parts = parseDateOnly(dateKey);
  if (!parts) return 0;
  return new Date(Date.UTC(parts.year, parts.month - 1, parts.day)).getUTCDay();
}

export function compareDateKeys(a: string, b: string): number {
  if (a === b) return 0;
  return a < b ? -1 : 1;
}

export function diffDaysBetweenDateKeys(fromKey: string, toKey: string): number {
  const a = parseDateOnly(fromKey);
  const b = parseDateOnly(toKey);
  if (!a || !b) return 0;
  const msA = Date.UTC(a.year, a.month - 1, a.day);
  const msB = Date.UTC(b.year, b.month - 1, b.day);
  return Math.round((msB - msA) / 86_400_000);
}

export function isOverdueDateKey(dateKey: string | null | undefined, todayKey: string): boolean {
  if (!dateKey) return false;
  return compareDateKeys(dateKey, todayKey) < 0;
}

export function formatDateKey(
  dateKey: string | null | undefined,
  format: DateFormatOption = 'DD MMM YYYY',
): string {
  if (!dateKey) return '—';
  const parts = parseDateOnly(dateKey);
  if (!parts) return dateKey;
  if (format === 'YYYY-MM-DD') return dateKey;
  const mName = MONTH_SHORT[parts.month - 1] ?? String(parts.month);
  if (format === 'MMM D, YYYY') {
    return `${mName} ${parts.day}, ${parts.year}`;
  }
  return `${String(parts.day).padStart(2, '0')} ${mName} ${parts.year}`;
}

export function formatTimestamp(
  iso: string | null | undefined,
  timeZone = 'Asia/Kolkata',
  dateFormat: DateFormatOption = 'DD MMM YYYY',
): string {
  if (!iso) return '—';
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return iso;
  try {
    const parts = new Intl.DateTimeFormat('en-CA', {
      timeZone,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      hour12: false,
    }).formatToParts(dt);
    const y = parts.find((p) => p.type === 'year')?.value ?? '2026';
    const m = parts.find((p) => p.type === 'month')?.value ?? '01';
    const d = parts.find((p) => p.type === 'day')?.value ?? '01';
    const hh = parts.find((p) => p.type === 'hour')?.value ?? '00';
    const mm = parts.find((p) => p.type === 'minute')?.value ?? '00';
    return `${formatDateKey(`${y}-${m}-${d}`, dateFormat)} · ${hh}:${mm}`;
  } catch {
    return dt.toISOString().slice(0, 16).replace('T', ' ');
  }
}

export function getGreetingForTimezone(timeZone = 'Asia/Kolkata'): string {
  try {
    const hourStr = new Intl.DateTimeFormat('en-US', {
      timeZone,
      hour: 'numeric',
      hour12: false,
    }).format(new Date());
    const hour = Number(hourStr);
    if (hour >= 5 && hour < 12) return 'Good morning';
    if (hour >= 12 && hour < 17) return 'Good afternoon';
    if (hour >= 17 && hour < 22) return 'Good evening';
    return 'Good night';
  } catch {
    return 'Welcome back';
  }
}

export function getDaysInMonth(year: number, month: number): number {
  return new Date(Date.UTC(year, month, 0)).getUTCDate();
}

export function getMonthGridDates(year: number, month: number): string[] {
  const firstWeekday = new Date(Date.UTC(year, month - 1, 1)).getUTCDay();
  const firstKey = toDateKey({ year, month, day: 1 });
  const startKey = addDaysToDateKey(firstKey, -firstWeekday);
  return Array.from({ length: 42 }, (_, idx) => addDaysToDateKey(startKey, idx));
}

export function getWeekDates(anchorKey: string): string[] {
  const dow = getDayOfWeekFromDateKey(anchorKey);
  const sundayKey = addDaysToDateKey(anchorKey, -dow);
  return Array.from({ length: 7 }, (_, idx) => addDaysToDateKey(sundayKey, idx));
}
