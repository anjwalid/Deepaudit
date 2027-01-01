import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { FilterSelect } from "@/pages/AgentAudit/components/WorkbenchUI";
import type { SandboxLevel } from "@/shared/api/agentTasks";
import { createSchedule, localZone, updateSchedule, type Repeat, type Schedule, type ScheduleKind } from "@/shared/api/schedules";
import { cn } from "@/shared/utils/utils";
import { dayKey, failure, fromKey, weekdayName } from "./shared";

export interface ProjectChoice { id: string; name: string; source_type?: string; default_branch?: string }

const field = "block w-full";

/** Prévoir un audit, ou modifier un audit déjà prévu. */
export function ScheduleDialog({ projects, schedule, day, onClose, onSaved }: {
  projects: ProjectChoice[]; schedule?: Schedule; day?: string; onClose: () => void; onSaved: (schedule: Schedule) => void;
}) {
  const { t } = useTranslation();
  const today = dayKey(new Date());
  const [project, setProject] = useState(schedule?.project_id ?? (projects.length === 1 ? projects[0].id : ""));
  const [kind, setKind] = useState<ScheduleKind>(schedule?.kind ?? "audit");
  const [date, setDate] = useState(schedule?.repeat === "none" ? schedule.start_date : day ?? schedule?.next_run_at?.slice(0, 10) ?? today);
  const [time, setTime] = useState(schedule?.time ?? "22:00");
  const [repeat, setRepeat] = useState<Repeat>(schedule?.repeat ?? "none");
  const [weekdays, setWeekdays] = useState<number[]>(schedule?.weekdays ?? []);
  const [sandbox, setSandbox] = useState<SandboxLevel>(schedule?.options.verification_level ?? "sandbox");
  const [budget, setBudget] = useState(schedule?.options.token_budget ? String(schedule.options.token_budget) : "");
  const [minutes, setMinutes] = useState(schedule?.options.max_minutes ? String(schedule.options.max_minutes) : "");
  const [branch, setBranch] = useState(schedule?.options.branch_name ?? "");
  const [name, setName] = useState(schedule?.name ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const chosen = projects.find(item => item.id === project);
  const dateDay = date ? (fromKey(date).getDay() + 6) % 7 : 0;
  // Sans choix, l'audit hebdomadaire suit le jour de la date.
  const days = weekdays.length ? weekdays : [dateDay];

  useEffect(() => setError(""), [project, date, time, repeat]);

  async function submit() {
    if (repeat === "none" && new Date(`${date}T${time}`).getTime() < Date.now() - 60_000) return setError(t("planning:pastDate"));
    setBusy(true);
    setError("");
    const body = {
      project_id: project, kind, start_date: date, time, timezone: localZone(), repeat, weekdays: repeat === "weekly" ? days : [],
      ...(name.trim() && { name: name.trim() }),
      options: {
        verification_level: sandbox, ...(Number(budget) > 0 && { token_budget: Number(budget) }),
        ...(Number(minutes) > 0 && { max_minutes: Number(minutes) }), ...(branch.trim() && { branch_name: branch.trim() }),
      },
    };
    try {
      const saved = schedule ? await updateSchedule(schedule.id, body) : await createSchedule(body);
      toast.success(t(schedule ? "planning:updated" : "planning:created"));
      onSaved(saved);
    } catch (problem) {
      setError(failure(problem) || t("planning:actionFailed"));
      setBusy(false);
    }
  }

  return <Dialog open onOpenChange={open => { if (!open && !busy) onClose(); }}>
    <DialogContent aria-describedby={undefined} className="max-h-[92dvh] gap-0 overflow-y-auto">
      <DialogHeader className="pb-4"><DialogTitle>{t(schedule ? "planning:editTitle" : "planning:newTitle")}</DialogTitle></DialogHeader>
      <form onSubmit={event => { event.preventDefault(); void submit(); }}>
        <div className="grid gap-4 px-6 pb-5 sm:grid-cols-2">
          <div className="space-y-1.5 sm:col-span-2"><Label htmlFor="plan-project">{t("planning:project")}</Label>
            <FilterSelect id="plan-project" required className={field} value={project} disabled={!!schedule || projects.length === 1} onChange={event => setProject(event.target.value)}>
              {projects.length !== 1 && <option value="">{t("planning:chooseProject")}</option>}
              {projects.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
            </FilterSelect></div>
          <div className="space-y-1.5 sm:col-span-2"><Label htmlFor="plan-kind">{t("planning:what")}</Label>
            <FilterSelect id="plan-kind" className={field} value={kind} onChange={event => setKind(event.target.value as ScheduleKind)}>
              {(["audit", "follow_up"] as const).map(value => <option key={value} value={value}>{t(`planning:kind_${value}`)}</option>)}
            </FilterSelect>
            {kind === "follow_up" && <p className="text-sm text-muted-foreground">{t("planning:followUpHint")}</p>}</div>
          <div className="space-y-1.5"><Label htmlFor="plan-date">{t(repeat === "none" ? "planning:date" : "planning:firstDate")}</Label>
            <Input id="plan-date" type="date" required min={schedule && repeat !== "none" ? undefined : today} value={date} onChange={event => setDate(event.target.value)} /></div>
          <div className="space-y-1.5"><Label htmlFor="plan-time">{t("planning:time")}</Label>
            <Input id="plan-time" type="time" required value={time} onChange={event => setTime(event.target.value)} /></div>
          <div className="space-y-1.5 sm:col-span-2"><Label htmlFor="plan-repeat">{t("planning:repeat")}</Label>
            <FilterSelect id="plan-repeat" className={field} value={repeat} onChange={event => setRepeat(event.target.value as Repeat)}>
              {(["none", "daily", "weekly", "monthly"] as const).map(value => <option key={value} value={value}>{t(`planning:repeat_${value}`)}</option>)}
            </FilterSelect>
            {repeat === "weekly" && <div role="group" aria-label={t("planning:weekdays")} className="flex flex-wrap gap-1 pt-1">
              {[0, 1, 2, 3, 4, 5, 6].map(index => <button key={index} type="button" aria-pressed={days.includes(index)} aria-label={weekdayName(index, "long")}
                onClick={() => setWeekdays(days.includes(index) ? (days.length > 1 ? days.filter(other => other !== index) : days) : [...days, index].sort())}
                className={cn("h-9 min-w-11 rounded-sm border border-input px-2 text-sm", days.includes(index) ? "border-primary bg-primary text-primary-foreground" : "bg-card hover:bg-muted")}>
                {weekdayName(index)}</button>)}
            </div>}
            {repeat !== "none" && <p className="text-sm text-muted-foreground">{t("planning:repeatHint")}</p>}</div>
          <div className="space-y-1.5 sm:col-span-2"><Label htmlFor="plan-sandbox">{t("agent:sandboxUse")}</Label>
            <FilterSelect id="plan-sandbox" className={field} value={sandbox} onChange={event => setSandbox(event.target.value as SandboxLevel)}>
              {(["sandbox", "analysis_only", "no_sandbox"] as const).map(level => <option key={level} value={level}>{t(`agent:sandboxLevel_${level}`)}</option>)}
            </FilterSelect>
            <p className="text-sm text-muted-foreground">{t(`agent:sandboxHint_${sandbox}`)}</p></div>
          <details className="border border-border sm:col-span-2" open={!!(budget || minutes || branch || name) || undefined}>
            <summary className="cursor-pointer px-3 py-2.5 text-sm font-semibold">{t("planning:more")}</summary>
            <div className="grid gap-4 border-t border-border p-3 sm:grid-cols-2">
              <div className="space-y-1.5"><Label htmlFor="plan-minutes">{t("planning:maxMinutes")}</Label>
                <Input id="plan-minutes" type="number" min={5} max={1440} placeholder={t("planning:noLimit")} value={minutes} onChange={event => setMinutes(event.target.value)} /></div>
              <div className="space-y-1.5"><Label htmlFor="plan-budget">{t("planning:tokenLimit")}</Label>
                <Input id="plan-budget" type="number" min={1000} max={200000000} placeholder={t("planning:noLimit")} value={budget} onChange={event => setBudget(event.target.value)} /></div>
              {chosen?.source_type !== "zip" && <div className="space-y-1.5"><Label htmlFor="plan-branch">{t("planning:branch")}</Label>
                <Input id="plan-branch" maxLength={255} placeholder={chosen?.default_branch} value={branch} onChange={event => setBranch(event.target.value)} /></div>}
              <div className="space-y-1.5"><Label htmlFor="plan-name">{t("planning:name")}</Label>
                <Input id="plan-name" maxLength={255} value={name} onChange={event => setName(event.target.value)} /></div>
            </div>
          </details>
          {error && <p role="alert" className="text-sm text-destructive sm:col-span-2">{error}</p>}
        </div>
        <DialogFooter>
          <Button type="button" variant="outline" disabled={busy} onClick={onClose}>{t("planning:cancel")}</Button>
          <Button type="submit" disabled={busy || !project}>{t(schedule ? "planning:save" : "planning:plan")}</Button>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>;
}
