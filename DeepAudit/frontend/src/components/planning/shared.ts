import type { AxiosError } from "axios";
import {
  Ban, CalendarClock, CircleCheck, CircleSlash, CircleX, Hourglass, LoaderCircle, TriangleAlert, type LucideIcon,
} from "lucide-react";
import { uiLocale } from "@/i18n";
import type { CalendarEvent, EventState, Schedule } from "@/shared/api/schedules";

type Translate = (key: string, options?: Record<string, unknown>) => string;

/** L'icône porte le même sens que la couleur : on comprend aussi sans distinguer les couleurs. */
export const stateIcons: Record<EventState, LucideIcon> = {
  planned: CalendarClock, waiting: Hourglass, running: LoaderCircle, completed: CircleCheck,
  failed: CircleX, cancelled: Ban, skipped: CircleSlash, missed: TriangleAlert,
};
export const stateTones: Record<EventState, string> = {
  planned: "border-sky-700/25 bg-sky-500/10 dark:border-sky-400/40 dark:bg-sky-400/20 text-sky-950 dark:text-sky-100",
  waiting: "border-sky-700/25 bg-sky-500/10 dark:border-sky-400/40 dark:bg-sky-400/20 text-sky-950 dark:text-sky-100",
  running: "border-amber-600/50 bg-amber-400/25 text-amber-950 dark:text-amber-100",
  completed: "border-emerald-700/25 bg-emerald-500/10 dark:border-emerald-400/40 dark:bg-emerald-400/20 text-emerald-950 dark:text-emerald-100",
  failed: "border-rose-700/25 bg-rose-500/10 dark:border-rose-400/40 dark:bg-rose-400/20 text-rose-950 dark:text-rose-100",
  missed: "border-rose-700/25 bg-rose-500/10 dark:border-rose-400/40 dark:bg-rose-400/20 text-rose-950 dark:text-rose-100",
  cancelled: "border-border bg-muted/60 text-foreground",
  skipped: "border-border bg-muted/60 text-foreground",
};

export const PLANNING_CHANGED = "deepaudit:planning";

export function failure(error: unknown): string | undefined {
  const detail = (error as AxiosError<{ detail?: unknown }>)?.response?.data?.detail;
  if (typeof detail === "string") return detail;
  const first = Array.isArray(detail) ? (detail[0] as { msg?: string })?.msg : undefined;
  return first?.replace(/^Value error, /, "");
}

const two = (value: number) => String(value).padStart(2, "0");
/** AAAA-MM-JJ dans le fuseau du navigateur. */
export const dayKey = (date: Date) => `${date.getFullYear()}-${two(date.getMonth() + 1)}-${two(date.getDate())}`;
export const fromKey = (key: string) => new Date(`${key}T00:00:00`);

/** « 9h », « 14h30 » en français, « 9:00 » en anglais. */
export function hour(value: Date | string) {
  const date = new Date(value);
  return hourText(`${two(date.getHours())}:${two(date.getMinutes())}`);
}
export function hourText(time: string) {
  const [hours, minutes] = time.split(":");
  return uiLocale() === "fr-FR" ? `${Number(hours)}h${minutes === "00" ? "" : minutes}` : `${Number(hours)}:${minutes}`;
}

export const longDay = (date: Date | string) => new Date(date).toLocaleDateString(uiLocale(), { weekday: "long", day: "numeric", month: "long" });

export function weekdayName(index: number, style: "short" | "long" = "short") {
  return new Date(2024, 0, 1 + index).toLocaleDateString(uiLocale(), { weekday: style }).replace(".", "");  // le 1er janvier 2024 est un lundi
}

export function duration(event: CalendarEvent) {
  if (!event.end) return "";
  const minutes = Math.max(1, Math.round((+new Date(event.end) - +new Date(event.at)) / 60000));
  const [hours, rest] = [Math.floor(minutes / 60), minutes % 60];
  return hours ? `${hours} h${rest ? ` ${rest} min` : ""}` : `${rest} min`;
}

export function what(event: Pick<CalendarEvent, "kind" | "verification_level">, t: Translate) {
  const kind = t(`planning:kind_${event.kind}`);
  return event.verification_level && event.verification_level !== "sandbox" ? `${kind}, ${t(`planning:short_${event.verification_level}`)}` : kind;
}

/** Les deux lignes sous le nom du projet, dans le petit message. */
export function summary(event: CalendarEvent, t: Translate): [string, string] {
  const first = what(event, t);
  const by = event.by ? t("planning:by", { name: event.by }) : "";
  if (event.state === "planned" || event.state === "waiting") {
    return [first, `${t(event.state === "waiting" ? "planning:waitingSince" : "planning:plannedAt", { hour: hour(event.at) })}${by}`];
  }
  if (event.state === "running") return [first, `${t("planning:runningSince", { hour: hour(event.at) })}${by}`];
  if (event.state === "completed") {
    const time = duration(event);
    const result = event.counts
      ? t("planning:followUpResult", { fixed: event.counts.fixed, present: event.counts.still_present })
      : event.findings ? t("planning:findings", { count: event.findings }) + (event.critical ? t("planning:critical", { count: event.critical }) : "") : t("planning:noFinding");
    return [time ? t("planning:doneIn", { what: first, time }) : first, result];
  }
  return [first, event.reason || t(`planning:state_${event.state}`)];
}

export function repeatText(schedule: Pick<Schedule, "repeat" | "weekdays" | "start_date">, t: Translate) {
  if (schedule.repeat === "weekly") {
    const days = schedule.weekdays.length ? schedule.weekdays : [(fromKey(schedule.start_date).getDay() + 6) % 7];
    return t("planning:everyWeek", { days: days.map(day => weekdayName(day, days.length > 2 ? "short" : "long")).join(", ") });
  }
  if (schedule.repeat === "monthly") return t("planning:everyMonth", { day: fromKey(schedule.start_date).getDate() });
  return t(`planning:repeat_${schedule.repeat}`);
}
