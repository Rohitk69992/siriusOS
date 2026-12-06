import type { WorkspaceSnapshot } from '@/types/domain';
import { compareDateKeys } from '@/utils/dates';

export type ScheduleItemSource =
  | 'event'
  | 'task'
  | 'revision'
  | 'milestone'
  | 'project'
  | 'goal';

export interface ScheduleItem {
  id: string;
  date: string;
  title: string;
  source: ScheduleItemSource;
  timeLabel?: string;
  route: string;
}

/**
 * Extracts all scheduled items across Calendar Events, Open Tasks,
 * Project Milestones/Deadlines, Goals, and Learning Revisions.
 */
export function buildWorkspaceSchedule(snapshot: WorkspaceSnapshot): {
  byDate: Map<string, ScheduleItem[]>;
  all: ScheduleItem[];
} {
  const byDate = new Map<string, ScheduleItem[]>();
  const all: ScheduleItem[] = [];

  const pushItem = (item: ScheduleItem) => {
    if (!item.date) return;
    all.push(item);
    const list = byDate.get(item.date) ?? [];
    list.push(item);
    byDate.set(item.date, list);
  };

  for (const ev of snapshot.calendarEvents) {
    if (ev.deletedAt) continue;
    pushItem({
      id: `ev-${ev.id}`,
      date: ev.date,
      title: ev.title,
      source: 'event',
      timeLabel: ev.allDay ? 'All day' : ev.startTime,
      route: '/execution/calendar',
    });
  }

  for (const t of snapshot.tasks) {
    if (t.deletedAt || t.archivedAt || t.status === 'done') continue;
    const d = t.scheduledDate || t.dueDate;
    if (d) {
      pushItem({
        id: `task-${t.id}`,
        date: d,
        title: t.title,
        source: 'task',
        route: '/execution/tasks',
      });
    }
  }

  for (const p of snapshot.projects) {
    if (p.deletedAt || p.archivedAt) continue;
    for (const ms of p.milestones) {
      if (!ms.completed && ms.targetDate) {
        pushItem({
          id: `ms-${ms.id}`,
          date: ms.targetDate,
          title: `${ms.title} (${p.name})`,
          source: 'milestone',
          route: `/execution/projects/${p.id}`,
        });
      }
    }
    if (p.targetDate && p.status !== 'completed' && p.status !== 'archived') {
      pushItem({
        id: `proj-${p.id}`,
        date: p.targetDate,
        title: `Project: ${p.name}`,
        source: 'project',
        route: `/execution/projects/${p.id}`,
      });
    }
  }

  for (const g of snapshot.goals) {
    if (g.deletedAt || g.archivedAt || g.status === 'completed' || !g.targetDate) continue;
    pushItem({
      id: `goal-${g.id}`,
      date: g.targetDate,
      title: `Goal: ${g.title}`,
      source: 'goal',
      route: '/learning/goals',
    });
  }

  for (const tr of snapshot.learningTracks) {
    if (tr.deletedAt || tr.archivedAt) continue;
    for (const mod of tr.modules) {
      for (const topic of mod.topics) {
        if (topic.nextRevisionDate) {
          pushItem({
            id: `rev-${topic.id}`,
            date: topic.nextRevisionDate,
            title: `Revise: ${topic.title}`,
            source: 'revision',
            route: '/learning/revision',
          });
        }
      }
    }
  }

  all.sort((a, b) => {
    const dCmp = compareDateKeys(a.date, b.date);
    if (dCmp !== 0) return dCmp;
    return (a.timeLabel ?? '99:99').localeCompare(b.timeLabel ?? '99:99');
  });

  return { byDate, all };
}
