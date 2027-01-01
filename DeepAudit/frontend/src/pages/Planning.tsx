import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";
import { ChevronLeft, ChevronRight, Plus } from "lucide-react";
import { toast } from "sonner";
import { EventDialog } from "@/components/planning/EventDialog";
import { ScheduleDialog } from "@/components/planning/ScheduleDialog";
import {
  PLANNING_CHANGED, dayKey, failure, fromKey, hour, longDay, stateIcons, stateTones, summary, weekdayName,
} from "@/components/planning/shared";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { uiLocale } from "@/i18n";
import { FilterSelect } from "@/pages/AgentAudit/components/WorkbenchUI";
import { api } from "@/shared/api/database";
import {
  getCalendar, listSchedules, moveSchedule, restoreSchedule, type CalendarEvent, type EventState, type Schedule,
} from "@/shared/api/schedules";
import { useAuth } from "@/shared/context/AuthContext";
import type { Project } from "@/shared/types";
import { getProjectCapabilities } from "@/shared/utils/permissions";
import { cn } from "@/shared/utils/utils";

const REFRESH_MS = 15_000;
const SHOWN = 3;
const SEEN = "deepaudit_planning_seen";
const legend: EventState[] = ["planned", "running", "completed", "failed", "skipped"];
const small = () => window.matchMedia?.("(max-width: 767px)").matches ?? false;

/** Les semaines complètes, du lundi au dimanche, qui couvrent le mois. */
function monthDays(month: Date) {
  const first = new Date(month.getFullYear(), month.getMonth(), 1 - ((month.getDay() + 6) % 7));
  const last = new Date(month.getFullYear(), month.getMonth() + 1, 0);
  const days: Date[] = [];
  for (let index = 0; days.length % 7 || days.length === 0 || days[days.length - 1] < last; index++) {
    days.push(new Date(first.getFullYear(), first.getMonth(), first.getDate() + index));
  }
  return days;
}

function Chip({ event, compact, onOpen, onHint, onDrag }: {
  event: CalendarEvent; compact?: boolean; onOpen: () => void; onHint: (target: HTMLElement | null) => void; onDrag: (dragging: boolean) => void;
}) {
  const { t } = useTranslation();
  const Icon = stateIcons[event.state];
  const movable = event.state === "planned" && event.can_edit;
  return <button type="button" draggable={movable} onClick={onOpen}
    onMouseEnter={item => onHint(item.currentTarget)} onMouseLeave={() => onHint(null)}
    onFocus={item => { if (item.currentTarget.matches(":focus-visible")) onHint(item.currentTarget); }} onBlur={() => onHint(null)}
    onDragStart={item => { item.dataTransfer.effectAllowed = "move"; item.dataTransfer.setData("text/plain", event.id); onHint(null); onDrag(true); }}
    onDragEnd={() => onDrag(false)}
    aria-label={`${hour(event.at)}, ${event.project_name}, ${t(`planning:state_${event.state}`)}`}
    className={cn("relative z-10 flex w-full min-w-0 items-center gap-1 rounded-sm border px-1.5 py-1 text-left text-sm leading-tight hover:brightness-95 dark:hover:brightness-125",
      stateTones[event.state], movable && "cursor-grab active:cursor-grabbing", compact && "max-md:flex-col max-md:items-start max-md:gap-0 max-md:px-1 max-md:text-xs")}>
    <Icon aria-hidden="true" className={cn("size-3.5 shrink-0", compact && "max-md:hidden", event.state === "running" && "motion-safe:animate-spin")} />
    <span className="shrink-0 font-semibold tabular-nums">{hour(event.at)}<span className={cn(compact && "max-md:hidden")}>{uiLocale() === "fr-FR" ? " :" : ""}</span></span>
    <span className="w-full min-w-0 truncate">{event.project_name}</span>
  </button>;
}

export default function Planning() {
  const { t } = useTranslation();
  const { user } = useAuth();
  const navigate = useNavigate();
  const now = new Date();
  const today = dayKey(now);
  const [month, setMonth] = useState(() => new Date(now.getFullYear(), now.getMonth(), 1));
  const [events, setEvents] = useState<CalendarEvent[] | null>(null);
  const [error, setError] = useState("");
  const [projects, setProjects] = useState<Project[]>([]);
  const [filter, setFilter] = useState("");
  const [form, setForm] = useState<{ day?: string; schedule?: Schedule } | null>(null);
  const [opened, setOpened] = useState<CalendarEvent | null>(null);
  const [dayOpen, setDayOpen] = useState("");
  const [hint, setHint] = useState<{ event: CalendarEvent; box: DOMRect } | null>(null);
  const [dragged, setDragged] = useState<CalendarEvent | null>(null);
  const [over, setOver] = useState("");
  const [moving, setMoving] = useState<{ event: CalendarEvent; to: string } | null>(null);
  const request = useRef(0);

  const days = useMemo(() => monthDays(month), [month]);
  const plannable = useMemo(() => projects.filter(project => getProjectCapabilities(project, user).can_scan), [projects, user]);

  const load = useCallback(async () => {
    const mine = ++request.current;
    const last = days[days.length - 1];
    try {
      const found = await getCalendar(days[0], new Date(last.getFullYear(), last.getMonth(), last.getDate() + 1), filter || undefined);
      if (mine !== request.current) return;
      setEvents(found);
      setError("");
    } catch (problem) {
      if (mine === request.current) setError(failure(problem) || t("planning:loadFailed"));
    }
  }, [days, filter, t]);

  useEffect(() => { setEvents(null); void load(); }, [load]);
  useEffect(() => {
    const timer = setInterval(() => { if (!document.hidden) void load(); }, REFRESH_MS);
    return () => clearInterval(timer);
  }, [load]);
  useEffect(() => { void api.getAllProjects().then(setProjects).catch(() => setProjects([])); }, []);
  useEffect(() => {
    // Le point rouge de l'icône disparaît quand on a ouvert le calendrier.
    try { localStorage.setItem(SEEN, new Date().toISOString()); } catch { /* stockage indisponible */ }
    window.dispatchEvent(new Event(PLANNING_CHANGED));
  }, []);
  useEffect(() => {
    if (!hint) return;
    const hide = () => setHint(null);
    window.addEventListener("scroll", hide, true);
    return () => window.removeEventListener("scroll", hide, true);
  }, [hint]);

  const byDay = useMemo(() => {
    const found = new Map<string, CalendarEvent[]>();
    for (const event of events ?? []) {
      const key = dayKey(new Date(event.at));
      found.set(key, [...(found.get(key) ?? []), event]);
    }
    return found;
  }, [events]);

  function changed() {
    window.dispatchEvent(new Event(PLANNING_CHANGED));
    void load();
  }

  function open(event: CalendarEvent) {
    setHint(null);
    setDayOpen("");
    if (event.link && event.state !== "missed") navigate(event.link);
    else setOpened(event);
  }

  async function edit(event: CalendarEvent) {
    try {
      const schedule = (await listSchedules(event.project_id)).find(item => item.id === event.schedule_id);
      if (!schedule) throw new Error();
      setOpened(null);
      setForm({ schedule });
    } catch (problem) {
      toast.error(failure(problem) || t("planning:actionFailed"));
    }
  }

  async function move(event: CalendarEvent, to: string, scope: "one" | "all") {
    setMoving(null);
    const from = dayKey(new Date(event.at));
    try {
      const moved = await moveSchedule(event.schedule_id!, event.at, to, scope);
      changed();
      toast.success(t("planning:movedTo", { date: longDay(fromKey(to)) }), {
        duration: 8000,
        action: {
          label: t("planning:undo"),
          onClick: () => void (async () => {
            try {
              if (event.repeat !== "none" && scope === "one") await restoreSchedule(event.schedule_id!, from, moved.id);
              else await moveSchedule(moved.id, moved.next_run_at!, from, "all");
            } catch (problem) {
              toast.error(failure(problem) || t("planning:actionFailed"));
            }
            changed();
          })(),
        },
      });
    } catch (problem) {
      toast.error(failure(problem) || t("planning:actionFailed"));
      changed();
    }
  }

  function drop(key: string) {
    const event = dragged;
    setDragged(null);
    setOver("");
    if (!event || key === dayKey(new Date(event.at)) || !canDrop(key, event)) return;
    // Décaler « tous les jours » n'a pas de sens : seule cette date bouge.
    if (event.repeat === "weekly" || event.repeat === "monthly") setMoving({ event, to: key });
    else void move(event, key, event.repeat === "none" ? "all" : "one");
  }

  function canDrop(key: string, event: CalendarEvent) {
    const target = fromKey(key), source = new Date(event.at);
    target.setHours(source.getHours(), source.getMinutes());
    return target.getTime() > Date.now();
  }

  function clickDay(key: string) {
    if (small() && byDay.has(key)) setDayOpen(key);
    else if (key >= today && plannable.length) setForm({ day: key });
  }

  const shift = (step: number) => setMonth(new Date(month.getFullYear(), month.getMonth() + step, 1));
  const title = month.toLocaleDateString(uiLocale(), { month: "long", year: "numeric" });
  const list = byDay.get(dayOpen) ?? [];

  return <div className="space-y-3 p-3 md:p-4">
    <div className="flex flex-wrap items-center gap-2">
      <Button variant="outline" size="icon" aria-label={t("planning:previousMonth")} onClick={() => shift(-1)}><ChevronLeft className="size-4" /></Button>
      <Button variant="outline" size="icon" aria-label={t("planning:nextMonth")} onClick={() => shift(1)}><ChevronRight className="size-4" /></Button>
      <h2 aria-live="polite" className="min-w-36 px-1 text-lg font-semibold first-letter:uppercase">{title}</h2>
      <Button variant="outline" onClick={() => setMonth(new Date(now.getFullYear(), now.getMonth(), 1))}>{t("planning:today")}</Button>
      <FilterSelect aria-label={t("planning:filterProject")} className="ml-auto w-full sm:w-60" value={filter} onChange={event => setFilter(event.target.value)}>
        <option value="">{t("planning:allProjects")}</option>
        {projects.map(project => <option key={project.id} value={project.id}>{project.name}</option>)}
      </FilterSelect>
      {plannable.length > 0 && <Button className="max-sm:w-full" onClick={() => setForm({})}><Plus className="mr-1.5 size-4" />{t("planning:planAudit")}</Button>}
    </div>

    {error && <div role="alert" className="flex flex-wrap items-center gap-3 border border-rose-700/30 bg-rose-500/10 px-4 py-3 text-sm">
      <span className="min-w-0 flex-1">{error}</span><Button size="sm" variant="outline" onClick={() => void load()}>{t("planning:retry")}</Button></div>}

    <div role="grid" aria-label={title} aria-busy={events === null && !error} className="border-l border-t border-border bg-card">
      <div role="row" className="grid grid-cols-7">
        {[0, 1, 2, 3, 4, 5, 6].map(index => <div key={index} role="columnheader" aria-label={weekdayName(index, "long")}
          className="border-b border-r border-border px-1 py-2 text-center text-sm font-semibold first-letter:uppercase">{weekdayName(index)}</div>)}
      </div>
      {Array.from({ length: days.length / 7 }, (_, week) => <div key={week} role="row" className="grid grid-cols-7">
        {days.slice(week * 7, week * 7 + 7).map(date => {
          const key = dayKey(date);
          const inside = date.getMonth() === month.getMonth();
          const found = byDay.get(key) ?? [];
          const shown = found.length > SHOWN + 1 ? found.slice(0, SHOWN) : found;
          const allowed = !!dragged && canDrop(key, dragged);
          const active = (key >= today && plannable.length > 0) || found.length > 0;
          return <div key={key} role="gridcell" aria-current={key === today ? "date" : undefined}
            onDragOver={event => { if (allowed) { event.preventDefault(); event.dataTransfer.dropEffect = "move"; if (over !== key) setOver(key); } }}
            onDrop={event => { event.preventDefault(); drop(key); }}
            className={cn("relative min-h-20 min-w-0 space-y-1 border-b border-r border-border p-1 md:min-h-32",
              !inside && "bg-muted/40", dragged && !allowed && "opacity-50", over === key && allowed && "bg-sky-500/15")}>
            <button type="button" onClick={() => clickDay(key)} disabled={!active} tabIndex={active ? 0 : -1}
              aria-label={t(key >= today && plannable.length ? "planning:planOn" : "planning:dayOf", { date: longDay(date) })}
              className={cn("block text-left text-sm tabular-nums after:absolute after:inset-0", active ? "cursor-pointer" : "cursor-default", !inside && "text-muted-foreground")}>
              <span className={cn("inline-grid h-6 min-w-6 place-items-center px-1", key === today && "bg-primary font-semibold text-primary-foreground")}>{date.getDate()}</span>
            </button>
            {shown.map(event => <Chip key={event.id} event={event} compact onOpen={() => small() ? setDayOpen(key) : open(event)}
              onDrag={dragging => { setDragged(dragging ? event : null); setOver(""); }}
              onHint={target => setHint(target && !small() ? { event, box: target.getBoundingClientRect() } : null)} />)}
            {found.length > shown.length && <button type="button" onClick={() => setDayOpen(key)}
              className="relative z-10 w-full rounded-sm px-1.5 py-0.5 text-left text-sm font-semibold hover:bg-muted max-md:px-1 max-md:text-xs">
              {t("planning:more_events", { value: found.length - shown.length })}</button>}
          </div>;
        })}
      </div>)}
    </div>

    <ul className="flex flex-wrap gap-x-5 gap-y-1.5 text-sm text-muted-foreground">
      {legend.map(state => { const Icon = stateIcons[state]; return <li key={state} className="flex items-center gap-1.5">
        <span className={cn("grid size-5 place-items-center rounded-sm border", stateTones[state])}><Icon aria-hidden="true" className="size-3" /></span>{t(`planning:legend_${state}`)}</li>; })}
    </ul>

    {hint && createPortal(<Hint {...hint} />, document.body)}

    {dayOpen && <Dialog open onOpenChange={isOpen => { if (!isOpen) setDayOpen(""); }}>
      <DialogContent aria-describedby={undefined} className="max-h-[92dvh] gap-0 overflow-y-auto">
        <DialogHeader className="pb-3"><DialogTitle className="first-letter:uppercase">{longDay(fromKey(dayOpen))}</DialogTitle></DialogHeader>
        <ul className="divide-y divide-border border-t border-border">{list.map(event => {
          const Icon = stateIcons[event.state];
          const [first, second] = summary(event, t);
          return <li key={event.id}><button type="button" onClick={() => open(event)} className="flex w-full items-start gap-3 px-6 py-3 text-left hover:bg-muted">
            <span className={cn("mt-0.5 grid size-6 shrink-0 place-items-center rounded-sm border", stateTones[event.state])}><Icon aria-hidden="true" className="size-3.5" /></span>
            <span className="min-w-0 text-sm"><span className="block break-words text-base font-semibold">{hour(event.at)} : {event.project_name}</span>
              <span className="block">{first}</span><span className="block break-words text-muted-foreground">{second}</span></span>
          </button></li>;
        })}</ul>
        {dayOpen >= today && plannable.length > 0 && <DialogFooter><Button onClick={() => { setForm({ day: dayOpen }); setDayOpen(""); }}>{t("planning:planThisDay")}</Button></DialogFooter>}
      </DialogContent>
    </Dialog>}

    {moving && <Dialog open onOpenChange={isOpen => { if (!isOpen) setMoving(null); }}>
      <DialogContent className="gap-4">
        <DialogHeader><DialogTitle className="pr-8">{t("planning:moveRepeated")}</DialogTitle>
          <DialogDescription>{t("planning:moveRepeatedHint", { project: moving.event.project_name, date: longDay(fromKey(moving.to)) })}</DialogDescription></DialogHeader>
        <DialogFooter>
          <Button variant="outline" onClick={() => setMoving(null)}>{t("planning:cancel")}</Button>
          <Button variant="outline" onClick={() => void move(moving.event, moving.to, "all")}>{t("planning:allNext")}</Button>
          <Button onClick={() => void move(moving.event, moving.to, "one")}>{t("planning:onlyThisOne")}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>}

    {opened && <EventDialog event={opened} onClose={() => setOpened(null)} onEdit={() => void edit(opened)} onChanged={changed} />}
    {form && <ScheduleDialog projects={form.schedule ? projects : plannable} schedule={form.schedule} day={form.day}
      onClose={() => setForm(null)} onSaved={() => { setForm(null); changed(); }} />}
  </div>;
}

/** Petit message sous la souris. Ce n'est pas une fenêtre : rien à fermer. */
function Hint({ event, box }: { event: CalendarEvent; box: DOMRect }) {
  const { t } = useTranslation();
  const [first, second] = summary(event, t);
  const above = box.bottom + 96 > window.innerHeight;
  return <div role="tooltip" className="pointer-events-none fixed z-[60] w-max max-w-80 rounded-sm bg-foreground px-3 py-2 text-sm text-background shadow-md"
    style={{ left: Math.max(8, Math.min(box.left, window.innerWidth - 328)), ...(above ? { bottom: window.innerHeight - box.top + 4 } : { top: box.bottom + 4 }) }}>
    <p className="break-words font-semibold">{event.project_name}</p><p className="truncate">{first}</p><p className="truncate">{second}</p>
  </div>;
}
