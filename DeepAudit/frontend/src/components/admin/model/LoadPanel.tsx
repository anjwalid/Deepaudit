import { useEffect, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";
import { Panel } from "@/components/layout/Panel";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { getLoad, updateLoad, type LoadLimits } from "@/shared/api/load";
import { serverReason } from "@/shared/api/serverClient";

const MAX = 16;
const limitsOf = ({ parallel_audits, audits_per_person, agents_per_audit, scan_requests, scan_gap_ms }: LoadLimits): LoadLimits =>
  ({ parallel_audits, audits_per_person, agents_per_audit, scan_requests, scan_gap_ms });

/** Combien d'audits à la fois. Le calcul montre ce que le service d'IA va recevoir. */
export function LoadPanel({ onChange }: { onChange: () => void }) {
  const { t } = useTranslation("load");
  const [saved, setSaved] = useState<LoadLimits | null>(null);
  const [draft, setDraft] = useState<LoadLimits | null>(null);
  const [failed, setFailed] = useState(false);
  const [saving, setSaving] = useState(false);

  function show(limits: LoadLimits) {
    setSaved(limitsOf(limits));
    setDraft(limitsOf(limits));
  }
  function load() {
    setFailed(false);
    getLoad().then(show).catch(() => setFailed(true));
  }
  useEffect(load, []);

  if (!draft) return <Panel title={t("title")}><p role={failed ? "alert" : "status"} className="px-4 py-6 text-center text-sm">
    {t(failed ? "loadFailed" : "common:loading")}{failed && <Button type="button" variant="outline" size="sm" className="ml-3" onClick={load}>{t("common:retry")}</Button>}
  </p></Panel>;

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!draft) return;
    setSaving(true);
    try {
      show(await updateLoad(draft));
      toast.success(t("saved"));
      onChange();
    } catch (error) {
      toast.error(serverReason(error) ?? t("saveFailed"));
    } finally {
      setSaving(false);
    }
  }

  const number = (key: keyof LoadLimits, { disabled = false, min = 1, max = MAX } = {}) => <div className="grid content-start gap-2">
    <Label htmlFor={`load-${key}`}>{t(key)}</Label>
    <Input id={`load-${key}`} type="number" inputMode="numeric" required={!disabled} disabled={disabled} min={min} max={max} className="w-28"
      value={draft[key] === null || Number.isNaN(draft[key]) ? "" : draft[key]} onChange={event => setDraft({ ...draft, [key]: event.target.valueAsNumber })} />
  </div>;
  const calls = draft.parallel_audits * draft.agents_per_audit;

  return <Panel title={t("title")} note={t("note")}>
    <form onSubmit={event => void save(event)} className="grid gap-4 p-4">
      <div className="grid gap-4 sm:grid-cols-3">
        {number("parallel_audits")}
        <div className="grid content-start gap-2">
          {number("audits_per_person", { disabled: draft.audits_per_person === null })}
          <div className="flex items-center gap-2">
            <Checkbox id="load-no-limit" checked={draft.audits_per_person === null}
              onCheckedChange={value => setDraft({ ...draft, audits_per_person: value === true ? null : saved?.audits_per_person ?? 1 })} />
            <Label htmlFor="load-no-limit" className="font-normal">{t("noLimit")}</Label>
          </div>
        </div>
        {number("agents_per_audit")}
      </div>
      {!Number.isNaN(calls) && <p className="text-sm text-muted-foreground">
        {t("calls", { audits: draft.parallel_audits, agents: draft.agents_per_audit, count: calls })}
      </p>}
      <fieldset className="border-t border-border pt-4">
        <legend className="float-left mb-3 w-full text-sm font-semibold">{t("fileScan")}</legend>
        <div className="clear-both grid gap-4 sm:grid-cols-3">{number("scan_requests")}{number("scan_gap_ms", { min: 0, max: 60_000 })}</div>
      </fieldset>
      <div><Button type="submit" disabled={saving || JSON.stringify(draft) === JSON.stringify(saved)}>{t("common:saveChanges")}</Button></div>
    </form>
  </Panel>;
}
