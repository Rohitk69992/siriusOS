import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { motion } from 'motion/react';
import { ChevronLeft, ChevronRight } from 'lucide-react';
import { useEffectiveMotion } from '@/hooks/useEffectiveMotion';
import { MOTION_SPRINGS } from '@/styles/motion';
import type { WorkspaceSnapshot } from '@/types/domain';
import type { WorkspacePreferences } from '@/types/settings';
import { formatDateKey, getMonthGridDates, parseDateOnly } from '@/utils/dates';
import { useRevisionCalendar, revisionItem } from '../utils/useRevisionCalendar';
import { buildWorkspaceSchedule } from '../utils/scheduleItems';

const WEEKDAY_SHORT = ['Su', 'Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa'];
const MONTH_NAMES = [
  'January',
  'February',
  'March',
  'April',
  'May',
  'June',
  'July',
  'August',
  'September',
  'October',
  'November',
  'December',
];

export interface CompactCalendarProps {
  snapshot: WorkspaceSnapshot;
  prefs?: WorkspacePreferences;
  todayKey: string;
  selectedDate: string;
  onSelectDate: (dateKey: string) => void;
}

export function CompactCalendar({
  snapshot,
  prefs,
  todayKey,
  selectedDate,
  onSelectDate,
}: CompactCalendarProps) {
  const { mode } = useEffectiveMotion();
  const df = prefs?.dateFormat ?? 'DD MMM YYYY';

  const initialParts = parseDateOnly(selectedDate) ?? parseDateOnly(todayKey) ?? { year: 2026, month: 12, day: 1 };
  const [viewYear, setViewYear] = useState(initialParts.year);
  const [viewMonth, setViewMonth] = useState(initialParts.month);

  const schedule = useMemo(() => buildWorkspaceSchedule(snapshot), [snapshot]);
  const monthGrid = useMemo(() => getMonthGridDates(viewYear, viewMonth), [viewYear, viewMonth]);

  const stepMonth = (delta: -1 | 1) => {
    const nextRaw = viewMonth + delta;
    if (nextRaw < 1) {
      setViewYear((y) => y - 1);
      setViewMonth(12);
    } else if (nextRaw > 12) {
      setViewYear((y) => y + 1);
      setViewMonth(1);
    } else {
      setViewMonth(nextRaw);
    }
  };

  const jumpToToday = () => {
    const tp = parseDateOnly(todayKey);
    if (tp) {
      setViewYear(tp.year);
      setViewMonth(tp.month);
    }
    onSelectDate(todayKey);
  };

  const revisions = useRevisionCalendar(monthGrid[0],selectedDate);
  const itemsForDay = schedule.byDate.get(selectedDate) ?? [];
  const selectedAgenda = [...itemsForDay,...(revisions.data?.selected ?? []).map(revisionItem)];
  const dayCount = itemsForDay.length + (revisions.data?.counts[selectedDate] ?? 0);
  const todayParts = parseDateOnly(todayKey);
  const showingTodayMonth =
    todayParts && todayParts.year === viewYear && todayParts.month === viewMonth;

  return (
    <div className="space-y-2.5">
      {/* Month Header */}
      <div className="flex items-center justify-between gap-2">
        <span className="text-[12.5px] font-medium text-[var(--text-primary)]">
          {MONTH_NAMES[viewMonth - 1]} {viewYear}
        </span>
        <div className="flex items-center gap-1">
          {(!showingTodayMonth || selectedDate !== todayKey) && (
            <button
              type="button"
              onClick={jumpToToday}
              className="rounded px-1.5 py-0.5 text-[11px] text-[var(--accent-primary)] hover:bg-[var(--bg-hover)] cursor-pointer transition-colors"
            >
              Today
            </button>
          )}
          <button
            type="button"
            aria-label="Previous month"
            onClick={() => stepMonth(-1)}
            className="rounded p-1 text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer transition-colors"
          >
            <ChevronLeft className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            aria-label="Next month"
            onClick={() => stepMonth(1)}
            className="rounded p-1 text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer transition-colors"
          >
            <ChevronRight className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {/* Day of Week Row */}
      <div className="grid grid-cols-7 text-center">
        {WEEKDAY_SHORT.map((d) => (
          <div key={d} className="py-0.5 text-[10.5px] font-medium text-[var(--text-muted)]">
            {d}
          </div>
        ))}
      </div>

      {/* Borderless Month Grid */}
      <div className="grid grid-cols-7 gap-y-0.5 text-center" role="grid" aria-label="Compact calendar">
        {monthGrid.map((dateKey) => {
          const parts = parseDateOnly(dateKey);
          const inCurrentMonth = parts?.month === viewMonth;
          const isToday = dateKey === todayKey;
          const isSelected = dateKey === selectedDate;
          const items = schedule.byDate.get(dateKey) ?? [];
          const hasRevision = !!revisions.data?.counts[dateKey] || items.some((i) => i.source === 'revision');
          const hasSchedule = items.some((i) => i.source !== 'revision');

          return (
            <button
              key={dateKey}
              type="button"
              aria-label={`Select ${dateKey}`}
              aria-pressed={isSelected}
              onClick={() => {
                onSelectDate(dateKey);
                if (parts && !inCurrentMonth) {
                  setViewYear(parts.year);
                  setViewMonth(parts.month);
                }
              }}
              className={`relative flex h-7 flex-col items-center justify-center rounded-[6px] text-[11.5px] tabular-nums cursor-pointer transition-colors ${
                isSelected
                  ? 'text-[var(--text-primary)] font-semibold'
                  : inCurrentMonth
                    ? 'text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]'
                    : 'text-[var(--text-muted)] opacity-40 hover:opacity-75'
              }`}
            >
              {isSelected &&
                (mode === 'off' ? (
                  <span
                    aria-hidden="true"
                    className="absolute inset-0.5 rounded-[5px] bg-[var(--accent-soft)] ring-1 ring-[var(--accent-border)]"
                  />
                ) : (
                  <motion.span
                    layoutId="utility-cal-selected"
                    transition={MOTION_SPRINGS.navIndicator}
                    aria-hidden="true"
                    className="absolute inset-0.5 rounded-[5px] bg-[var(--accent-soft)] ring-1 ring-[var(--accent-border)]"
                  />
                ))}
              <span
                className={`relative z-10 leading-none ${
                  isToday && !isSelected ? 'text-[var(--accent-primary)] font-semibold' : ''
                }`}
              >
                {parts?.day ?? ''}
              </span>
              {(hasSchedule || hasRevision) && (
                <span className="relative z-10 mt-0.5 flex items-center gap-0.5" aria-hidden="true">
                  {hasSchedule && <span className="h-1 w-1 rounded-full bg-[var(--accent-primary)]" />}
                  {hasRevision && <span className="h-1 w-1 rounded-full bg-[var(--status-warning)]" />}
                </span>
              )}
            </button>
          );
        })}
      </div>

      {/* Selected Date Inline Agenda */}
      <div className="border-t border-[var(--border-subtle)] pt-2 space-y-1.5">
        <div className="flex items-center justify-between text-[11px]">
          <span className="font-mono text-[var(--text-muted)]">
            {selectedDate === todayKey ? 'Today' : formatDateKey(selectedDate, df)}
          </span>
          <Link
            to="/execution/calendar"
            className="text-[var(--text-muted)] hover:text-[var(--accent-primary)] transition-colors"
          >
            Calendar →
          </Link>
        </div>

        {revisions.isError && <button onClick={() => void revisions.refetch()}>Retry calendar revisions</button>}
        {selectedAgenda.length === 0 ? (
          <p className="text-[12px] text-[var(--text-muted)]">No scheduled items for this day.</p>
        ) : (
          <div className="space-y-1">
            {selectedAgenda.slice(0, 4).map((item) => (
              <Link
                key={item.id}
                to={item.route}
                title={item.title}
                className="flex items-center justify-between gap-2 rounded-[5px] px-1.5 py-1 text-[12px] hover:bg-[var(--bg-hover)] transition-colors"
              >
                <span className="flex items-center gap-1.5 min-w-0">
                  <span
                    className={`h-1.5 w-1.5 rounded-full shrink-0 ${
                      item.source === 'revision'
                        ? 'bg-[var(--status-warning)]'
                        : item.source === 'milestone' || item.source === 'project'
                          ? 'bg-[var(--status-success)]'
                          : 'bg-[var(--accent-primary)]'
                    }`}
                  />
                  <span className="truncate text-[var(--text-primary)]">{item.title}</span>
                </span>
                {item.timeLabel && (
                  <span className="font-mono text-[10.5px] text-[var(--text-muted)] shrink-0">
                    {item.timeLabel}
                  </span>
                )}
              </Link>
            ))}
            {dayCount > 4 && (
              <Link
                to="/execution/calendar"
                className="block px-1.5 text-[11px] text-[var(--accent-primary)] hover:underline"
              >
                +{dayCount - 4} more on Calendar
              </Link>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
