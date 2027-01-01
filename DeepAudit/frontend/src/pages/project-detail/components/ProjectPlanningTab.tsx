import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { CalendarDays, Pause, Pencil, Play, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { EmptyRow, Panel } from "@/components/layout/Panel";
import { ScheduleDialog } from "@/components/planning/ScheduleDialog";
import { PLANNING_CHANGED, failure, hourText, longDay, repeatText } from "@/components/planning/shared";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { deleteSchedule, listSchedules, pauseSchedule, resumeSchedule, type Schedule } from "@/shared/api/schedules";
import type { Project, ProjectCapabilities } from "@/shared/types";

const head = "px-4 py-2.5 text-left font-semibold";
const cell = "block px-4 py-1 align-top md:table-cell md:py-3";

/** Les audits prévus de ce projet. Mêmes données que le calendrier. */
export function ProjectPlanningTab({ project, caps }: { project: Project; caps: ProjectCapabilities }) {
  const { t } = useTranslation();
  const [schedules, setSchedules] = useState<Schedule[] | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [form, setForm] = useState<{ schedule?: Schedule } | null>(null);
  const [removing, setRemoving] = useState<Schedule | null>(null);

  const load = useCallback(async () => {
    try {
      setSchedules(await listSchedules(project.id));
      setError("");
    } catch (problem) {
      setError(failure(problem) || t("planning:loadFailed"));
    }
  }, [project.id, t]);
  useEffect(() => { void load(); }, [load]);

  function changed() {
    window.dispatchEvent(new Event(PLANNING_CHANGED));
    void load();
  }

  async function act(schedule: Schedule, work: () => Promise<unknown>, done: string) {
    setBusy(schedule.id);
    try {
      await work();
      toast.success(t(done));
      setRemoving(null);
      changed();
    } catch (problem) {
      toast.error(failure(problem) || t("planning:actionFailed"));
    } finally {
      setBusy("");
    }
  }

  const plan = caps.can_scan && <Button size="sm" onClick={() => setForm({})}><Plus className="mr-1.5 size-4" />{t("planning:planAudit")}</Button>;
  return <Panel title={t("planning:projectTitle")} note={t("planning:projectNote")} tools={<>
    <Button asChild size="sm" variant="outline"><Link to="/planning"><CalendarDays className="mr-1.5 size-4" />{t("planning:openCalendar")}</Link></Button>
    {plan}
  </>}>
    {error ? <EmptyRow title={error} action={<Button size="sm" variant="outline" onClick={() => void load()}>{t("planning:retry")}</Button>} />
      : schedules === null ? <p role="status" className="px-4 py-10 text-center text-sm text-muted-foreground">{t("planning:loading")}</p>
      : !schedules.length ? <EmptyRow title={t("planning:emptyTitle")} hint={t(caps.can_scan ? "planning:emptyHint" : "planning:emptyReadOnly")} />
      : <table className="block w-full text-sm md:table">
        <thead className="hidden border-b border-border bg-muted/40 md:table-header-group"><tr>
          {["when", "what", "repeat", "attacks", "state"].map(key => <th key={key} scope="col" className={head}>{t(`planning:${key}`)}</th>)}
          <th scope="col" className={head}><span className="sr-only">{t("planning:actions")}</span></th>
        </tr></thead>
        <tbody className="block divide-y divide-border md:table-row-group">{schedules.map(schedule => <tr key={schedule.id} className="block py-2 md:table-row md:py-0">
          <td className={cell}>
            <span className="block font-semibold first-letter:uppercase">{schedule.next_run_at ? longDay(schedule.next_run_at) : t("planning:notPlanned")}</span>
            <span className="text-muted-foreground">{hourText(schedule.time)}{schedule.created_by && t("planning:by", { name: schedule.created_by })}</span></td>
          <td className={cell}>{schedule.name && <span className="block break-words font-semibold">{schedule.name}</span>}{t(`planning:kind_${schedule.kind}`)}</td>
          <td className={`${cell} first-letter:uppercase`}>{repeatText(schedule, t)}</td>
          <td className={cell}><span className="md:hidden">{t("planning:attacks")} : </span>{t(`planning:attacks_${schedule.options.verification_level ?? "sandbox"}`)}</td>
          <td className={cell}><span className={`cyber-badge ${schedule.enabled ? "cyber-badge-info" : schedule.stop_reason ? "cyber-badge-danger" : "cyber-badge-muted"}`}>
            {t(schedule.enabled ? "planning:active" : schedule.stop_reason ? "planning:stopped" : "planning:onPause")}</span>
            {schedule.stop_reason && <span className="mt-1 block max-w-64 break-words text-muted-foreground">{schedule.stop_reason}</span>}</td>
          <td className={cell}>{schedule.can_edit && <div className="flex gap-1 md:justify-end">
            <Button size="icon" variant="outline" title={t("planning:edit")} aria-label={t("planning:edit")} disabled={busy === schedule.id} onClick={() => setForm({ schedule })}><Pencil className="size-4" /></Button>
            {schedule.enabled
              ? <Button size="icon" variant="outline" title={t("planning:pause")} aria-label={t("planning:pause")} disabled={busy === schedule.id} onClick={() => void act(schedule, () => pauseSchedule(schedule.id), "planning:paused")}><Pause className="size-4" /></Button>
              : <Button size="icon" variant="outline" title={t("planning:resume")} aria-label={t("planning:resume")} disabled={busy === schedule.id} onClick={() => void act(schedule, () => resumeSchedule(schedule.id), "planning:resumed")}><Play className="size-4" /></Button>}
            <Button size="icon" variant="outline" title={t("planning:delete")} aria-label={t("planning:delete")} disabled={busy === schedule.id} onClick={() => setRemoving(schedule)}><Trash2 className="size-4" /></Button>
          </div>}</td>
        </tr>)}</tbody>
      </table>}
    {form && <ScheduleDialog projects={[project]} schedule={form.schedule} onClose={() => setForm(null)} onSaved={() => { setForm(null); changed(); }} />}
    {removing && <Dialog open onOpenChange={open => { if (!open) setRemoving(null); }}>
      <DialogContent className="gap-4">
        <DialogHeader><DialogTitle>{t("planning:deleteTitle")}</DialogTitle><DialogDescription>{t("planning:deleteHint")}</DialogDescription></DialogHeader>
        <DialogFooter><Button variant="outline" onClick={() => setRemoving(null)}>{t("planning:cancel")}</Button>
          <Button variant="destructive" disabled={!!busy} onClick={() => void act(removing, () => deleteSchedule(removing.id), "planning:deleted")}>{t("planning:confirmDelete")}</Button></DialogFooter>
      </DialogContent>
    </Dialog>}
  </Panel>;
}
