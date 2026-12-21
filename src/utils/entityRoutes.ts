import type { EntityType } from '@/types/domain';

export const routes: Record<EntityType,string> = {
  note:'/knowledge/notes/',resource:'/knowledge/vault/',project:'/execution/projects/',
  task:'/execution/tasks?task=',goal:'/learning/goals?goal=',learning_topic:'/learning?topic=',
  learning_track:'/learning?track=',database:'/knowledge/databases?db=',attachment:'/knowledge/library?item=',
  calendar_event:'/execution/calendar?event=',inbox:'/inbox?item=',collection:'/knowledge/vault?collection=',
};
