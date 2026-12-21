import { useMemo } from 'react';
import { Link } from 'react-router-dom';
import { Calendar as CalendarIcon } from 'lucide-react';
import type { WorkspaceSnapshot } from '@/types/domain';
import type { WorkspacePreferences } from '@/types/settings';
import { addDaysToDateKey, compareDateKeys, formatDateKey } from '@/utils/dates';
import { useRevisionCalendar, revisionItem } from '../utils/useRevisionCalendar';
import { buildWorkspaceSchedule } from '../utils/scheduleItems';

export interface UpcomingAgendaProps {
  snapshot: WorkspaceSnapshot;
  prefs?: WorkspacePreferences;
  todayKey: string;
}

export function UpcomingAgenda({ snapshot, prefs, todayKey }: UpcomingAgendaProps) {
  const df = prefs?.dateFormat ?? 'DD MMM YYYY';
  const horizonKey = addDaysToDateKey(todayKey, 21);

  const revisions = useRevisionCalendar(todayKey,todayKey);
  const upcomingItems = useMemo(() => {
    const { all } = buildWorkspaceSchedule(snapshot);
    return [...all,...(revisions.data?.upcoming ?? []).map(revisionItem)]
      .sort((a,b) => compareDateKeys(a.date,b.date))
      .filter((item) => {
        if (item.source === 'revision') {
          return compareDateKeys(item.date, horizonKey) <= 0;
        }
        return (
          compareDateKeys(item.date, todayKey) >= 0 &&
          compareDateKeys(item.date, horizonKey) <= 0
        );
      })
      .slice(0, 5);
  }, [snapshot, todayKey, horizonKey, revisions.data]);

  return (
    <div className="space-y-2">
      {revisions.isError && <button onClick={() => void revisions.refetch()}>Retry upcoming revisions</button>}
      {upcomingItems.length === 0 ? (
        <div className="space-y-1.5">
          <p className="text-[12px] text-[var(--text-muted)]">No upcoming events or deadlines.</p>
          <Link
            to="/execution/calendar"
            className="inline-block text-[11.5px] font-medium text-[var(--accent-primary)] hover:underline"
          >
            View Calendar →
          </Link>
        </div>
      ) : (
        <>
          <div className="divide-y divide-[var(--border-subtle)]">
            {upcomingItems.map((item) => {
              const isOverdue = compareDateKeys(item.date, todayKey) < 0;
              const isToday = item.date === todayKey;
              return (
                <Link
                  key={item.id}
                  to={item.route}
                  title={item.title}
                  className="flex items-center justify-between gap-2 py-1.5 text-[12.5px] hover:text-[var(--accent-primary)] transition-colors group"
                >
                  <span className="flex items-center gap-2 min-w-0">
                    <CalendarIcon className="w-3.5 h-3.5 text-[var(--text-muted)] group-hover:text-[var(--accent-primary)] shrink-0" />
                    <span className="truncate text-[var(--text-primary)]">{item.title}</span>
                  </span>
                  <span
                    className={`font-mono text-[11px] shrink-0 ${
                      isOverdue
                        ? 'text-[var(--status-warning)]'
                        : isToday
                          ? 'text-[var(--accent-primary)]'
                          : 'text-[var(--text-muted)]'
                    }`}
                  >
                    {isOverdue
                      ? 'Due'
                      : isToday
                        ? item.timeLabel ?? 'Today'
                        : `${formatDateKey(item.date, df)}${item.timeLabel ? ` · ${item.timeLabel}` : ''}`}
                  </span>
                </Link>
              );
            })}
          </div>
          <div className="pt-0.5 text-right">
            <Link
              to="/execution/calendar"
              className="text-[11.5px] text-[var(--text-muted)] hover:text-[var(--text-primary)] transition-colors"
            >
              View Calendar →
            </Link>
          </div>
        </>
      )}
    </div>
  );
}
