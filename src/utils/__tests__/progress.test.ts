import { describe, expect, it } from 'vitest';
import type { Goal, LearningTrack, Project, Task } from '@/types/domain';
import {
  calculateGoalProgress,
  calculateProjectProgress,
  calculateTrackProgress,
} from '@/utils/progress';

const makeTask = (id: string, status: Task['status'], projectId: string | null = 'p1'): Task => ({
  id,
  title: id,
  description: '',
  status,
  priority: 'medium',
  subtasks: [],
  dependencyIds: [],
  projectId,
  goalId: 'g1',
  learningTopicId: null,
  resourceIds: [],
  noteIds: [],
  tagIds: [],
  pinnedToday: false,
  sortOrder: 0,
  createdAt: '2026-12-01T00:00:00.000Z',
  updatedAt: '2026-12-01T00:00:00.000Z',
});

describe('Progress calculations across projects, goals, and learning tracks', () => {
  it('derives project progress from tasks, milestones, or explicit manual override', () => {
    const project: Project = {
      id: 'p1',
      name: 'SiriusOS',
      category: 'software',
      description: '',
      objective: '',
      status: 'active',
      progressMode: 'tasks',
      milestones: [
        { id: 'm1', title: 'M1', completed: true },
        { id: 'm2', title: 'M2', completed: false },
      ],
      resourceIds: [],
      noteIds: [],
      attachmentIds: [],
      logs: [],
      experiments: [],
      favorite: false,
      pinned: false,
      createdAt: '2026-12-01T00:00:00.000Z',
      updatedAt: '2026-12-01T00:00:00.000Z',
    };
    const tasks = [makeTask('t1', 'done'), makeTask('t2', 'todo'), makeTask('t3', 'done')];

    expect(calculateProjectProgress(project, tasks).percentage).toBe(67);
    expect(
      calculateProjectProgress({ ...project, progressMode: 'milestones' }, tasks).percentage,
    ).toBe(50);
    const manual = calculateProjectProgress(
      { ...project, progressMode: 'manual', manualProgressPct: 80 },
      tasks,
    );
    expect(manual.percentage).toBe(80);
    expect(manual.isManual).toBe(true);
  });

  it('derives transparent goal progress', () => {
    const goal: Goal = {
      id: 'g1',
      title: 'Goal 1',
      description: '',
      horizon: 'quarterly',
      status: 'in_progress',
      progressMode: 'tasks',
      milestones: [],
      projectIds: ['p1'],
      trackIds: [],
      createdAt: '2026-12-01T00:00:00.000Z',
      updatedAt: '2026-12-01T00:00:00.000Z',
    };
    const tasks = [makeTask('t1', 'done'), makeTask('t2', 'in_progress')];
    expect(calculateGoalProgress(goal, tasks, []).percentage).toBe(50);
  });

  it('keeps learning topic completion separate from competency level', () => {
    const track: LearningTrack = {
      id: 'tr1',
      name: 'ML',
      description: '',
      objective: '',
      prerequisiteTrackIds: [],
      resourceIds: [],
      noteIds: [],
      favorite: false,
      createdAt: '2026-12-01T00:00:00.000Z',
      updatedAt: '2026-12-01T00:00:00.000Z',
      modules: [
        {
          id: 'm1',
          title: 'Mod 1',
          description: '',
          sortOrder: 0,
          topics: [
            {
              id: 'tp1',
              trackId: 'tr1',
              moduleId: 'm1',
              title: 'Watched video only',
              description: '',
              completed: true,
              competencyLevel: 1,
              resourceIds: [],
              noteIds: [],
              activities: [],
              practiceQuestions: [],
              revisionHistory: [],
            },
            {
              id: 'tp2',
              trackId: 'tr1',
              moduleId: 'm1',
              title: 'Mastered topic',
              description: '',
              completed: true,
              competencyLevel: 5,
              resourceIds: [],
              noteIds: [],
              activities: [],
              practiceQuestions: [],
              revisionHistory: [],
            },
          ],
        },
      ],
    };

    const summary = calculateTrackProgress(track);
    expect(summary.completionPct).toBe(100);
    expect(summary.averageCompetency).toBe(3);
    expect(summary.masteredTopics).toBe(1);
  });
});
