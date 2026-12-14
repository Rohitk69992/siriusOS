import { useQuery } from '@tanstack/react-query';
import { serverMode } from '@/services/workspace';
import { request } from '@/services/workspaceApi';
import type { ScheduleItem } from './scheduleItems';

type Preview = {id:string; date:string; title:string};
type Calendar = {counts:Record<string,number>; selected:Preview[]; upcoming:Preview[]};

export function useRevisionCalendar(start:string, selected:string) {
  return useQuery({
    queryKey:['server','revision-calendar',start,selected], enabled:serverMode, gcTime:0, retry:false,
    queryFn:({signal}) => request<Calendar>('learning/revision-calendar?' + new URLSearchParams({start,selected}), {signal}),
  });
}

export function revisionItem(topic: Preview): ScheduleItem {
  return {id:'rev-' + topic.id, date:topic.date, title:'Revise: ' + topic.title,
    source:'revision', route:'/learning/revision'};
}
