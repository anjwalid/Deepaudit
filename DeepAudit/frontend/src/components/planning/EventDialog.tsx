import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { deleteSchedule, launchRun, pauseSchedule, removeRun, type CalendarEvent } from "@/shared/api/schedules";
import { failure, hour, longDay, summary } from "./shared";

/** La fiche d'un audit prévu, ou d'un audit qui n'a pas pu partir. */
export function EventDialog({ event, onClose, onEdit, onChanged }: {
  event: CalendarEvent; onClose: () => void; onEdit: () => void; onChanged: () => void;
}) {
  const { t } = useTranslation();
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [first, second] = summary(event, t);
  const repeated = event.repeat !== "none";

  async function act(work: () => Promise<unknown>, done: string) {
    setBusy(true);
    try {
      await work();
      toast.success(t(done));
      onChanged();
      onClose();
    } catch (problem) {
      toast.error(failure(problem) || t("planning:actionFailed"));
      setBusy(false);
    }
  }

  const planned = event.schedule_id && event.can_edit;
  const stuck = event.run_id && event.can_edit;
  return <Dialog open onOpenChange={open => { if (!open) onClose(); }}>
    <DialogContent aria-describedby={undefined} className="max-h-[92dvh] gap-0 overflow-y-auto">
      <DialogHeader className="pb-3"><DialogTitle className="break-words pr-8">{event.project_name}</DialogTitle></DialogHeader>
      <div className="space-y-1 px-6 pb-5">
        <p className="font-semibold first-letter:uppercase">{longDay(event.at)}, {hour(event.at)}</p>
        <p>{first}</p>
        <p className="break-words text-muted-foreground">{second}</p>
        {repeated && <p className="text-muted-foreground">{t(`planning:repeat_${event.repeat}`)}</p>}
        <p className="pt-1"><Link className="underline underline-offset-2" to={`/projects/${event.project_id}?tab=planning`}>{t("planning:openProject")}</Link></p>
      </div>
      {confirming ? <DialogFooter>
        <Button variant="outline" disabled={busy} onClick={() => setConfirming(false)}>{t("planning:cancel")}</Button>
        {repeated && <Button variant="outline" disabled={busy} onClick={() => void act(() => deleteSchedule(event.schedule_id!, event.at), "planning:dateRemoved")}>{t("planning:onlyThisOne")}</Button>}
        <Button variant="destructive" disabled={busy} onClick={() => void act(() => deleteSchedule(event.schedule_id!), "planning:deleted")}>{t(repeated ? "planning:deleteAll" : "planning:confirmDelete")}</Button>
      </DialogFooter> : planned ? <DialogFooter>
        <Button variant="outline" disabled={busy} onClick={() => setConfirming(true)}>{t("planning:delete")}</Button>
        <Button variant="outline" disabled={busy} onClick={() => void act(() => pauseSchedule(event.schedule_id!), "planning:paused")}>{t("planning:pause")}</Button>
        <Button disabled={busy} onClick={onEdit}>{t("planning:edit")}</Button>
      </DialogFooter> : stuck ? <DialogFooter>
        <Button variant="outline" disabled={busy} onClick={() => void act(() => removeRun(event.run_id!), "planning:removed")}>{t("planning:remove")}</Button>
        {event.state !== "waiting" && <Button disabled={busy} onClick={() => void act(() => launchRun(event.run_id!), "planning:willStart")}>{t("planning:launchNow")}</Button>}
      </DialogFooter> : null}
    </DialogContent>
  </Dialog>;
}
