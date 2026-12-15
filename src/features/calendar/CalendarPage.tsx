import { useMemo, useState } from 'react';
import { ChevronLeft, ChevronRight, Plus, Trash2 } from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Dialog } from '@/components/ui/Dialog';
import { Input, NativeSelect, Textarea } from '@/components/ui/Input';
import { SpatialSurface } from '@/components/ui/SpatialSurface';
import { PageHeader } from '@/components/ui/WorkspacePrimitives';
import {
  useWorkspaceMutation,
  useWorkspacePreferences,
  useWorkspaceSnapshot,
} from '@/hooks/useWorkspaceData';
import { workspaceService } from '@/services/workspace';
import { useUIStore } from '@/stores/useUIStore';
import type { CalendarEvent } from '@/types/domain';
import {
  addDaysToDateKey,
  formatDateKey,
  getMonthGridDates,
  getTodayDateKey,
  getWeekDates,
  parseDateOnly,
} from '@/utils/dates';

interface DerivedCalendarItem {
  id: string;
  date: string;
  title: string;
  source: 'event' | 'task' | 'project' | 'goal' | 'revision';
  timeLabel?: string;
  eventRecord?: CalendarEvent;
}

const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const MONTHS = [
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

export function CalendarPage() {
  const { data: snapshot } = useWorkspaceSnapshot();
  const { data: prefs } = useWorkspacePreferences();
  const pushToast = useUIStore((s) => s.pushToast);

  const tz = prefs?.timezone ?? 'Asia/Kolkata';
  const df = prefs?.dateFormat ?? 'DD MMM YYYY';
  const todayKey = getTodayDateKey(tz);

  const [viewMode, setViewMode] = useState<'month' | 'week' | 'day'>('month');
  const [selectedDate, setSelectedDate] = useState(todayKey);
  const [modalOpen, setModalOpen] = useState(false);
  const [editingEvent, setEditingEvent] = useState<CalendarEvent | null>(null);
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [date, setDate] = useState(todayKey);
  const [startTime, setStartTime] = useState('09:00');
  const [endTime, setEndTime] = useState('10:00');
  const [allDay, setAllDay] = useState(false);
  const [category, setCategory] = useState<CalendarEvent['category']>('personal');

  const createEvent = useWorkspaceMutation(
    (p: Parameters<typeof workspaceService.createCalendarEvent>[0]) =>
      workspaceService.createCalendarEvent(p),
  );
  const updateEvent = useWorkspaceMutation(
    ({ id, patch }: { id: string; patch: Partial<CalendarEvent> }) =>
      workspaceService.updateCalendarEvent(id, patch),
  );
  const deleteEvent = useWorkspaceMutation((id: string) =>
    workspaceService.softDeleteCalendarEvent(id),
  );

  const itemsByDate = useMemo(() => {
    const map = new Map<string, DerivedCalendarItem[]>();
    if (!snapshot) return map;

    const pushItem = (item: DerivedCalendarItem) => {
      if (!item.date) return;
      const list = map.get(item.date) ?? [];
      list.push(item);
      map.set(item.date, list);
    };

    for (const ev of snapshot.calendarEvents) {
      if (ev.deletedAt) continue;
      pushItem({
        id: `ev-${ev.id}`,
        date: ev.date,
        title: ev.title,
        source: 'event',
        timeLabel: ev.allDay ? 'All day' : ev.startTime,
        eventRecord: ev,
      });
    }

    for (const t of snapshot.tasks) {
      if (t.deletedAt || t.archivedAt || t.status === 'done') continue;
      const d = t.scheduledDate || t.dueDate;
      if (d) pushItem({ id: `task-${t.id}`, date: d, title: t.title, source: 'task' });
    }

    for (const p of snapshot.projects) {
      if (p.deletedAt || p.archivedAt || !p.targetDate) continue;
      pushItem({ id: `proj-${p.id}`, date: p.targetDate, title: `Project due: ${p.name}`, source: 'project' });
    }

    for (const g of snapshot.goals) {
      if (g.deletedAt || g.archivedAt || !g.targetDate) continue;
      pushItem({ id: `goal-${g.id}`, date: g.targetDate, title: `Goal: ${g.title}`, source: 'goal' });
    }

    for (const tr of snapshot.learningTracks) {
      if (tr.deletedAt) continue;
      for (const m of tr.modules) {
        for (const tp of m.topics) {
          if (tp.nextRevisionDate) {
            pushItem({
              id: `rev-${tp.id}`,
              date: tp.nextRevisionDate,
              title: `Revise: ${tp.title}`,
              source: 'revision',
            });
          }
        }
      }
    }

    return map;
  }, [snapshot]);

  if (!snapshot) return null;

  const activeParts = parseDateOnly(selectedDate) ?? { year: 2026, month: 12, day: 1 };
  const monthGrid = getMonthGridDates(activeParts.year, activeParts.month);
  const weekGrid = getWeekDates(selectedDate);

  const openCreateModal = (targetDate = selectedDate) => {
    setEditingEvent(null);
    setTitle('');
    setDescription('');
    setDate(targetDate);
    setStartTime('09:00');
    setEndTime('10:00');
    setAllDay(false);
    setCategory('personal');
    setModalOpen(true);
  };

  const openEditModal = (ev: CalendarEvent) => {
    setEditingEvent(ev);
    setTitle(ev.title);
    setDescription(ev.description);
    setDate(ev.date);
    setStartTime(ev.startTime ?? '09:00');
    setEndTime(ev.endTime ?? '10:00');
    setAllDay(ev.allDay);
    setCategory(ev.category);
    setModalOpen(true);
  };

  const handleSaveEvent = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return;
    const payload = {
      title: title.trim(),
      description: description.trim(),
      date,
      startTime: allDay ? undefined : startTime,
      endTime: allDay ? undefined : endTime,
      allDay,
      category,
      linkedEntity: null,
    };
    if (editingEvent) {
      await updateEvent.mutateAsync({ id: editingEvent.id, patch: payload });
      pushToast({ title: 'Event updated', variant: 'success' });
    } else {
      await createEvent.mutateAsync(payload);
      pushToast({ title: 'Event scheduled', variant: 'success' });
    }
    setModalOpen(false);
  };

  const stepPeriod = (delta: -1 | 1) => {
    if (viewMode === 'day') {
      setSelectedDate(addDaysToDateKey(selectedDate, delta));
    } else if (viewMode === 'week') {
      setSelectedDate(addDaysToDateKey(selectedDate, delta * 7));
    } else {
      const m = activeParts.month + delta;
      const nextY = m < 1 ? activeParts.year - 1 : m > 12 ? activeParts.year + 1 : activeParts.year;
      const nextM = m < 1 ? 12 : m > 12 ? 1 : m;
      setSelectedDate(`${nextY}-${String(nextM).padStart(2, '0')}-01`);
    }
  };

  const selectedAgenda = itemsByDate.get(selectedDate) ?? [];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Calendar"
        actions={
          <div className="flex items-center gap-3">
            <span className="hidden sm:inline text-xs font-mono text-[var(--text-muted)]">
              {tz}
            </span>
            <Button
              size="sm"
              variant="primary"
              icon={<Plus className="w-3.5 h-3.5" />}
              onClick={() => openCreateModal(selectedDate)}
            >
              New Event
            </Button>
          </div>
        }
      />

      {/* Spatial Calendar Toolbar */}
      <SpatialSurface level="panel" className="p-2.5 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1.5">
          <Button size="xs" variant="secondary" onClick={() => setSelectedDate(todayKey)}>
            Today
          </Button>
          <Button
            size="xs"
            variant="ghost"
            aria-label="Previous period"
            icon={<ChevronLeft className="w-4 h-4" />}
            onClick={() => stepPeriod(-1)}
          />
          <Button
            size="xs"
            variant="ghost"
            aria-label="Next period"
            icon={<ChevronRight className="w-4 h-4" />}
            onClick={() => stepPeriod(1)}
          />
          <span className="text-sm font-semibold text-[var(--text-primary)] ml-2 tracking-tight">
            {MONTHS[activeParts.month - 1]} {activeParts.year}
          </span>
        </div>

        <div className="flex items-center rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-0.5 text-xs">
          {(['month', 'week', 'day'] as const).map((m) => (
            <button
              key={m}
              type="button"
              onClick={() => setViewMode(m)}
              className={`rounded-[var(--radius-sm)] px-3 py-1 capitalize cursor-pointer transition-colors ${
                viewMode === m
                  ? 'bg-[var(--bg-active)] text-[var(--text-primary)] font-medium'
                  : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
              }`}
            >
              {m}
            </button>
          ))}
        </div>
      </SpatialSurface>

      <div className="grid grid-cols-1 lg:grid-cols-[1fr_300px] gap-6 items-start">
        {viewMode === 'month' && (
          <SpatialSurface level="workspace" className="overflow-x-auto">
            <div className="min-w-[600px]">
              <div className="grid grid-cols-7 border-b border-[var(--border-subtle)] bg-[var(--bg-elevated)]/60">
                {WEEKDAYS.map((w) => (
                  <div
                    key={w}
                    className="px-3 py-2 text-[11px] font-medium uppercase tracking-[0.06em] text-[var(--text-muted)]"
                  >
                    {w}
                  </div>
                ))}
              </div>
              <div className="grid grid-cols-7">
                {monthGrid.map((dKey) => {
                  const p = parseDateOnly(dKey)!;
                  const inMonth = p.month === activeParts.month;
                  const isToday = dKey === todayKey;
                  const isSelected = dKey === selectedDate;
                  const dayItems = itemsByDate.get(dKey) ?? [];
                  return (
                    <button
                      key={dKey}
                      type="button"
                      onClick={() => setSelectedDate(dKey)}
                      className={`min-h-[96px] border-b border-r border-[var(--border-subtle)] p-2 text-left align-top transition-colors cursor-pointer ${
                        isSelected
                          ? 'bg-[var(--accent-soft)]/50 ring-1 ring-inset ring-[var(--border-focus)]/50'
                          : 'hover:bg-[var(--bg-hover)]'
                      } ${!inMonth ? 'opacity-40' : ''}`}
                    >
                      <div className="flex items-center justify-between">
                        <span
                          className={`inline-flex h-6 w-6 items-center justify-center rounded-full font-mono text-[11px] tabular-nums ${
                            isToday
                              ? 'bg-[var(--accent-primary)] text-[var(--text-on-accent)] font-semibold shadow-[var(--shadow-accent-glow)]'
                              : 'text-[var(--text-secondary)]'
                          }`}
                        >
                          {p.day}
                        </span>
                      </div>
                      <div className="mt-1.5 space-y-1">
                        {dayItems.slice(0, 3).map((it) => (
                          <div
                            key={it.id}
                            className="truncate rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-1.5 py-0.5 text-[10.5px] text-[var(--text-primary)]"
                          >
                            {it.title}
                          </div>
                        ))}
                        {dayItems.length > 3 && (
                          <div className="text-[10px] font-mono text-[var(--accent-starlight)] px-1">
                            +{dayItems.length - 3} more
                          </div>
                        )}
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          </SpatialSurface>
        )}

        {viewMode === 'week' && (
          <SpatialSurface level="workspace" className="grid grid-cols-1 sm:grid-cols-7 divide-y sm:divide-y-0 sm:divide-x divide-[var(--border-subtle)] overflow-hidden">
            {weekGrid.map((dKey) => {
              const dayItems = itemsByDate.get(dKey) ?? [];
              return (
                <div
                  key={dKey}
                  className={`p-3 min-h-[180px] space-y-2 cursor-pointer transition-colors ${
                    dKey === selectedDate ? 'bg-[var(--accent-soft)]/40' : 'hover:bg-[var(--bg-hover)]'
                  }`}
                  onClick={() => setSelectedDate(dKey)}
                >
                  <div className="text-xs font-mono font-medium tabular-nums text-[var(--text-primary)]">
                    {formatDateKey(dKey, df)}
                  </div>
                  {dayItems.length === 0 ? (
                    <p className="text-[11px] text-[var(--text-muted)]">No items</p>
                  ) : (
                    <ul className="space-y-1">
                      {dayItems.map((it) => (
                        <li
                          key={it.id}
                          className="rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-2 py-1 text-[11px] truncate text-[var(--text-primary)]"
                        >
                          {it.title}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              );
            })}
          </SpatialSurface>
        )}

        {viewMode === 'day' && (
          <SpatialSurface level="workspace" className="p-4 space-y-3">
            <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-2.5">
              <h2 className="text-sm font-medium text-[var(--text-primary)]">
                Agenda for {formatDateKey(selectedDate, df)}
              </h2>
              <Button size="xs" variant="ghost" onClick={() => openCreateModal(selectedDate)}>
                + Add Event
              </Button>
            </div>
            {selectedAgenda.length === 0 ? (
              <p className="text-xs text-[var(--text-muted)] py-6 text-center">Nothing scheduled for this date.</p>
            ) : (
              <ul className="divide-y divide-[var(--border-subtle)]">
                {selectedAgenda.map((it) => (
                  <li
                    key={it.id}
                    className="flex items-center justify-between py-2.5 text-xs"
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      <Badge variant="accent">{it.source}</Badge>
                      <span className="font-medium text-[var(--text-primary)] truncate">
                        {it.title}
                      </span>
                    </div>
                    {it.timeLabel && (
                      <span className="font-mono text-[var(--text-muted)] tabular-nums shrink-0">
                        {it.timeLabel}
                      </span>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </SpatialSurface>
        )}

        {/* Selected Date Agenda Rail */}
        <SpatialSurface level="panel" className="p-4 space-y-3">
          <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-2">
            <div className="text-xs font-semibold text-[var(--text-primary)]">
              {formatDateKey(selectedDate, df)}
            </div>
            <Button size="xs" variant="ghost" onClick={() => openCreateModal(selectedDate)}>
              + Event
            </Button>
          </div>
          {selectedAgenda.length === 0 ? (
            <div className="space-y-2.5 py-3">
              <p className="text-xs text-[var(--text-muted)]">No scheduled events.</p>
              <Button size="xs" variant="secondary" onClick={() => openCreateModal(selectedDate)}>
                Create event
              </Button>
            </div>
          ) : (
            <ul className="divide-y divide-[var(--border-subtle)]">
              {selectedAgenda.map((item) => (
                <li key={item.id} className="py-2.5 text-xs space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <Badge variant="neutral">{item.source}</Badge>
                    {item.timeLabel && (
                      <span className="font-mono text-[11px] tabular-nums text-[var(--text-muted)]">
                        {item.timeLabel}
                      </span>
                    )}
                  </div>
                  <div className="font-medium text-[var(--text-primary)]">{item.title}</div>
                  {item.eventRecord && (
                    <div className="flex items-center gap-2 pt-1">
                      <button
                        type="button"
                        onClick={() => openEditModal(item.eventRecord!)}
                        className="text-[11px] text-[var(--accent-primary)] hover:underline cursor-pointer"
                      >
                        Edit
                      </button>
                      <button
                        type="button"
                        onClick={() => deleteEvent.mutate(item.eventRecord!.id)}
                        className="inline-flex items-center gap-0.5 text-[11px] text-[var(--status-error)] hover:underline cursor-pointer"
                      >
                        <Trash2 className="w-3 h-3" /> Delete
                      </button>
                    </div>
                  )}
                </li>
              ))}
            </ul>
          )}
        </SpatialSurface>
      </div>

      <Dialog
        open={modalOpen}
        onOpenChange={setModalOpen}
        title={editingEvent ? 'Edit Event' : 'Schedule Calendar Event'}
        maxWidth="sm"
      >
        <form onSubmit={handleSaveEvent} className="space-y-3">
          <Input
            label="Event Title"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            autoFocus
            required
          />
          <Textarea
            label="Description"
            rows={2}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />
          <div className="grid grid-cols-2 gap-2">
            <Input label="Date" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
            <NativeSelect
              label="Category"
              value={category}
              onChange={(e) => setCategory(e.target.value as CalendarEvent['category'])}
            >
              <option value="personal">Personal</option>
              <option value="academic">Academic</option>
              <option value="project">Project</option>
              <option value="revision">Revision</option>
              <option value="deadline">Deadline</option>
            </NativeSelect>
          </div>
          <label className="inline-flex items-center gap-2 text-xs cursor-pointer">
            <input
              type="checkbox"
              checked={allDay}
              onChange={(e) => setAllDay(e.target.checked)}
            />
            All day event
          </label>
          {!allDay && (
            <div className="grid grid-cols-2 gap-2">
              <Input
                label="Start Time"
                type="time"
                value={startTime}
                onChange={(e) => setStartTime(e.target.value)}
              />
              <Input
                label="End Time"
                type="time"
                value={endTime}
                onChange={(e) => setEndTime(e.target.value)}
              />
            </div>
          )}
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="ghost" onClick={() => setModalOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary">
              {editingEvent ? 'Save Changes' : 'Create Event'}
            </Button>
          </div>
        </form>
      </Dialog>
    </div>
  );
}
