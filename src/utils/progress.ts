import type { Goal, LearningTrack, Project, Task } from '@/types/domain';

export interface ProgressBreakdown {
  percentage: number;
  completed: number;
  total: number;
  explanation: string;
  isManual: boolean;
}

export function calculateProjectProgress(project: Project, tasks: Task[]): ProgressBreakdown {
  if (project.progressMode === 'manual') {
    const pct = clampPct(project.manualProgressPct ?? 0);
    return {
      percentage: pct,
      completed: pct,
      total: 100,
      explanation: `Manual progress override (${pct}%)`,
      isManual: true,
    };
  }

  if (project.progressMode === 'milestones') {
    const total = project.milestones.length;
    const completed = project.milestones.filter((m) => m.completed).length;
    const pct = total === 0 ? 0 : Math.round((completed / total) * 100);
    return {
      percentage: pct,
      completed,
      total,
      explanation:
        total === 0
          ? 'No milestones defined'
          : `${completed} of ${total} milestones completed`,
      isManual: false,
    };
  }

  const projectTasks = tasks.filter(
    (t) => !t.deletedAt && !t.archivedAt && t.projectId === project.id,
  );
  const total = projectTasks.length;
  const completed = projectTasks.filter((t) => t.status === 'done').length;
  const pct = total === 0 ? 0 : Math.round((completed / total) * 100);
  return {
    percentage: pct,
    completed,
    total,
    explanation:
      total === 0 ? 'No linked tasks yet' : `${completed} of ${total} linked tasks done`,
    isManual: false,
  };
}

export function calculateGoalProgress(
  goal: Goal,
  tasks: Task[],
  projects: Project[],
): ProgressBreakdown {
  if (goal.progressMode === 'manual') {
    const pct = clampPct(goal.manualProgressPct ?? 0);
    return {
      percentage: pct,
      completed: pct,
      total: 100,
      explanation: `Manual progress override (${pct}%)`,
      isManual: true,
    };
  }

  if (goal.progressMode === 'milestones') {
    const total = goal.milestones.length;
    const completed = goal.milestones.filter((m) => m.completed).length;
    const pct = total === 0 ? 0 : Math.round((completed / total) * 100);
    return {
      percentage: pct,
      completed,
      total,
      explanation:
        total === 0
          ? 'No milestones defined'
          : `${completed} of ${total} milestones completed`,
      isManual: false,
    };
  }

  const goalTasks = tasks.filter(
    (t) =>
      !t.deletedAt &&
      !t.archivedAt &&
      (t.goalId === goal.id || (t.projectId && goal.projectIds.includes(t.projectId))),
  );
  if (goalTasks.length > 0) {
    const completed = goalTasks.filter((t) => t.status === 'done').length;
    const pct = Math.round((completed / goalTasks.length) * 100);
    return {
      percentage: pct,
      completed,
      total: goalTasks.length,
      explanation: `${completed} of ${goalTasks.length} associated tasks done`,
      isManual: false,
    };
  }

  const linkedProjects = projects.filter(
    (p) => !p.deletedAt && goal.projectIds.includes(p.id),
  );
  if (linkedProjects.length > 0) {
    const avg = Math.round(
      linkedProjects.reduce((acc, p) => acc + calculateProjectProgress(p, tasks).percentage, 0) /
        linkedProjects.length,
    );
    return {
      percentage: avg,
      completed: avg,
      total: 100,
      explanation: `Average across ${linkedProjects.length} linked project(s)`,
      isManual: false,
    };
  }

  return {
    percentage: 0,
    completed: 0,
    total: 0,
    explanation: 'No linked tasks, projects, or milestones yet',
    isManual: false,
  };
}

export interface TrackProgressSummary {
  completionPct: number;
  completedTopics: number;
  totalTopics: number;
  averageCompetency: number;
  masteredTopics: number; // Level >= 4
}

export function calculateTrackProgress(track: LearningTrack): TrackProgressSummary {
  const allTopics = track.modules.flatMap((m) => m.topics);
  const totalTopics = allTopics.length;
  if (totalTopics === 0) {
    return {
      completionPct: 0,
      completedTopics: 0,
      totalTopics: 0,
      averageCompetency: 0,
      masteredTopics: 0,
    };
  }
  const completedTopics = allTopics.filter((t) => t.completed).length;
  const masteredTopics = allTopics.filter((t) => t.competencyLevel >= 4).length;
  const sumComp = allTopics.reduce((acc, t) => acc + t.competencyLevel, 0);
  return {
    completionPct: Math.round((completedTopics / totalTopics) * 100),
    completedTopics,
    totalTopics,
    averageCompetency: Number((sumComp / totalTopics).toFixed(2)),
    masteredTopics,
  };
}

export const COMPETENCY_LABELS: Record<number, string> = {
  0: 'Level 0 — Not started',
  1: 'Level 1 — Introduced',
  2: 'Level 2 — Understands theory',
  3: 'Level 3 — Implements with assistance',
  4: 'Level 4 — Implements independently',
  5: 'Level 5 — Teaches & optimizes independently',
};

function clampPct(value: number): number {
  return Math.max(0, Math.min(100, Math.round(value)));
}
