import {
  AlertTriangle,
  Archive,
  BookMarked,
  CheckCircle2,
  Circle,
  Clock,
  Eye,
  Flame,
  Minus,
} from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import type { Priority, ResourceStatus, TaskStatus } from '@/types/domain';

export function PriorityBadge({ priority }: { priority: Priority }) {
  switch (priority) {
    case 'urgent':
      return (
        <Badge variant="error" icon={<Flame className="w-3 h-3" aria-hidden="true" />}>
          Urgent
        </Badge>
      );
    case 'high':
      return (
        <Badge variant="warning" icon={<AlertTriangle className="w-3 h-3" aria-hidden="true" />}>
          High
        </Badge>
      );
    case 'medium':
      return (
        <Badge variant="accent" icon={<Minus className="w-3 h-3" aria-hidden="true" />}>
          Medium
        </Badge>
      );
    case 'low':
      return <Badge variant="neutral">Low</Badge>;
    default:
      return <Badge variant="neutral">None</Badge>;
  }
}

export function ResourceStatusBadge({ status }: { status: ResourceStatus }) {
  switch (status) {
    case 'unread':
      return (
        <Badge variant="info" icon={<Circle className="w-2.5 h-2.5" aria-hidden="true" />}>
          Unread
        </Badge>
      );
    case 'in_progress':
      return (
        <Badge variant="warning" icon={<Clock className="w-3 h-3" aria-hidden="true" />}>
          In progress
        </Badge>
      );
    case 'completed':
      return (
        <Badge variant="success" icon={<CheckCircle2 className="w-3 h-3" aria-hidden="true" />}>
          Completed
        </Badge>
      );
    case 'reference':
      return (
        <Badge variant="accent" icon={<BookMarked className="w-3 h-3" aria-hidden="true" />}>
          Reference
        </Badge>
      );
    case 'archived':
      return (
        <Badge variant="neutral" icon={<Archive className="w-3 h-3" aria-hidden="true" />}>
          Archived
        </Badge>
      );
  }
}

export function TaskStatusBadge({ status }: { status: TaskStatus }) {
  switch (status) {
    case 'backlog':
      return <Badge variant="neutral">Backlog</Badge>;
    case 'todo':
      return (
        <Badge variant="info" icon={<Circle className="w-2.5 h-2.5" aria-hidden="true" />}>
          To do
        </Badge>
      );
    case 'in_progress':
      return (
        <Badge variant="warning" icon={<Clock className="w-3 h-3" aria-hidden="true" />}>
          In progress
        </Badge>
      );
    case 'in_review':
      return (
        <Badge variant="accent" icon={<Eye className="w-3 h-3" aria-hidden="true" />}>
          In review
        </Badge>
      );
    case 'done':
      return (
        <Badge variant="success" icon={<CheckCircle2 className="w-3 h-3" aria-hidden="true" />}>
          Done
        </Badge>
      );
  }
}
