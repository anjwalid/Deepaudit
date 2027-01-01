import { QueueNotice } from "@/components/audit/QueueNotice";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import type { AxiosError } from "axios";
import { Check, ChevronDown, CircleAlert, Download, FlaskConical, Play, RotateCcw, Square, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { EmptyRow, Facts, Panel } from "@/components/layout/Panel";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Progress } from "@/components/ui/progress";
import { Textarea } from "@/components/ui/textarea";
import { uiLocale } from "@/i18n";
import { EvidenceCode, FilterSelect, Severity } from "@/pages/AgentAudit/components/WorkbenchUI";
import type { AgentTask } from "@/shared/api/agentTasks";
import {
  cancelFixReview, createFixReview, deleteFixReview, downloadFixReport, getFixReview, listFixReviews, resumeFixReview,
  retryFixItem, setFixVerdict, startFixReview, uploadBaseZip, type FixReview, type FixReviewItem, type FixReviewMode,
  type FixReviewSummary, type FixVerdict, type NewFinding, type SandboxScope,
} from "@/shared/api/fixReviews";
import type { Project } from "@/shared/types";
import type { getProjectCapabilities } from "@/shared/utils/permissions";
import { cn } from "@/shared/utils/utils";
import { uploadZipFile } from "@/shared/utils/zipStorage";

type Capabilities = ReturnType<typeof getProjectCapabilities>;
type Filter = FixVerdict | "unchecked" | "new";

export const POLL_MS = 3000;
const verdicts: FixVerdict[] = ["fixed", "still_present", "needs_review"];
const tones: Record<Filter, string> = {
  fixed: "bg-emerald-500/10 text-emerald-900 dark:text-emerald-200",
  still_present: "bg-rose-500/10 text-rose-900 dark:text-rose-200",
  needs_review: "bg-amber-500/15 text-amber-950 dark:text-amber-200",
  unchecked: "bg-muted text-foreground",
  new: "bg-sky-500/10 text-sky-900 dark:text-sky-200",
};
const badges: Record<Filter, string> = {
  fixed: "cyber-badge-success", still_present: "cyber-badge-danger", needs_review: "cyber-badge-warning",
  unchecked: "cyber-badge-muted", new: "cyber-badge-info",
};

function reason(error: unknown): string | undefined {
  const detail = (error as AxiosError<{ detail?: unknown }>)?.response?.data?.detail;
  return typeof detail === "string" ? detail : undefined;
}

const day = (value: string) => new Date(value).toLocaleDateString(uiLocale(), { day: "numeric", month: "short", year: "numeric" });
const place = (file: string | null, line: number | null) => file ? `${file}${line ? `:${line}` : ""}` : "";

function Notice({ tone = "warning", children }: { tone?: "warning" | "danger" | "info"; children: ReactNode }) {
  return <div role={tone === "danger" ? "alert" : "status"} className={cn("flex items-start gap-2.5 border-b border-border px-4 py-3 text-sm",
    tone === "danger" ? "bg-rose-500/10" : tone === "warning" ? "bg-amber-500/10" : "bg-muted/50")}>
    <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" /><div className="min-w-0 flex-1 break-words">{children}</div>
  </div>;
}

function FileInput({ id, label, disabled, onFile }: { id: string; label: string; disabled?: boolean; onFile: (file: File | null) => void }) {
  return <input id={id} type="file" accept=".zip" aria-label={label} disabled={disabled} onChange={event => onFile(event.target.files?.[0] ?? null)}
    className="block w-full max-w-md text-sm file:mr-3 file:h-9 file:cursor-pointer file:rounded-sm file:border file:border-input file:bg-card file:px-3 file:text-sm file:font-semibold hover:file:bg-muted" />;
}

function NewReview({ project, caps, tasks, reviews, onCreated, onClose }: {
  project: Project; caps: Capabilities; tasks: AgentTask[]; reviews: FixReviewSummary[];
  onCreated: (review: FixReview) => void; onClose?: () => void;
}) {
  const { t } = useTranslation();
  const latest = reviews.find(review => review.status === "completed");
  const [base, setBase] = useState(latest ? `review:${latest.id}` : `task:${tasks[0]?.id}`);
  const [file, setFile] = useState<File | null>(null);
  const [branch, setBranch] = useState("");
  const [step, setStep] = useState<"" | "uploading" | "creating">("");
  const [error, setError] = useState("");
  const zip = project.source_type === "zip";

  async function submit() {
    setError("");
    try {
      if (file) {
        setStep("uploading");
        const sent = await uploadZipFile(project.id, file);
        if (!sent.success) throw new Error(sent.message);
      }
      setStep("creating");
      const [kind, id] = base.split(":");
      onCreated(await createFixReview({
        project_id: project.id, ...(kind === "review" ? { base_review_id: id } : { base_task_id: id }),
        ...(branch.trim() && { branch_name: branch.trim() }),
      }));
    } catch (failure) {
      setError(reason(failure) || (failure instanceof Error && !("response" in failure) && failure.message) || t("followUp:actionFailed"));
      setStep("");
    }
  }

  return <form className="space-y-5 px-4 py-5" onSubmit={event => { event.preventDefault(); void submit(); }}>
    <div className="space-y-1.5">
      <Label htmlFor="follow-base">{t("followUp:start_base")}</Label>
      <FilterSelect id="follow-base" className="block w-full max-w-md" value={base} onChange={event => setBase(event.target.value)}>
        {reviews.filter(review => review.status === "completed").map(review => <option key={review.id} value={`review:${review.id}`}>
          {t("followUp:reviewOf", { number: review.number, date: day(review.created_at) })}</option>)}
        {tasks.map(task => <option key={task.id} value={`task:${task.id}`}>
          {t("followUp:auditOf", { date: day(task.created_at), count: task.findings_count ?? 0 })}</option>)}
      </FilterSelect>
    </div>
    {zip ? <div className="space-y-1.5">
      <Label htmlFor="follow-zip">{t("followUp:newCode")}</Label>
      {caps.can_manage_source ? <>
        <FileInput id="follow-zip" label={t("followUp:newCode")} disabled={!!step} onFile={setFile} />
        <p className="text-xs text-muted-foreground">{t(file ? "followUp:zipHint" : "followUp:zipKeep")}</p>
      </> : <p className="text-sm text-muted-foreground">{t("followUp:noSourceRight")}</p>}
    </div> : <div className="space-y-1.5">
      <Label htmlFor="follow-branch">{t("followUp:branch")}</Label>
      <Input id="follow-branch" className="max-w-md" value={branch} placeholder={project.default_branch} onChange={event => setBranch(event.target.value)} />
      <p className="text-xs text-muted-foreground">{t("followUp:branchHint")}</p>
    </div>}
    {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
    <div className="flex flex-wrap gap-2">
      <Button type="submit" disabled={!!step}>{t(step === "uploading" ? "followUp:uploading" : step ? "followUp:preparing" : "followUp:compare")}</Button>
      {onClose && <Button type="button" variant="outline" disabled={!!step} onClick={onClose}>{t("followUp:cancel")}</Button>}
    </div>
  </form>;
}

function Names({ title, values }: { title: string; values: string[] }) {
  if (!values.length) return null;
  return <div><h3 className="text-sm font-semibold">{title}</h3>
    <ul className="mt-1 max-h-48 space-y-0.5 overflow-y-auto font-mono text-xs">{values.map(value => <li key={value} className="break-all">{value}</li>)}</ul></div>;
}

function Preview({ review, canScan, busy, act, discard }: {
  review: FixReview; canScan: boolean; busy: boolean; act: (work: () => Promise<FixReview>) => Promise<boolean>; discard: () => void;
}) {
  const { t } = useTranslation();
  const changes = review.changes!;
  const nothingOld = review.items.length === 0;
  const [mode, setMode] = useState<FixReviewMode>(!changes.known ? "fixes" : nothingOld ? "new" : "both");
  const [scope, setScope] = useState<SandboxScope>("high");
  const [budget, setBudget] = useState("");
  const files = [...(changes.added ?? []).map(path => `+ ${path}`), ...(changes.modified ?? []).map(path => `~ ${path}`),
    ...(changes.deleted ?? []).map(path => `- ${path}`), ...(changes.moved ?? []).map(([from, to]) => `${from} → ${to}`)];

  async function giveBase(file: File | null) {
    if (!file || !review.base_task_id) return;
    await act(async () => {
      const { exact } = await uploadBaseZip(review.base_task_id!, file);
      toast.success(t(exact ? "followUp:baseZipDone" : "followUp:baseZipOther"));
      await deleteFixReview(review.id);
      return createFixReview({ project_id: review.project_id, base_task_id: review.base_task_id!, ...(review.branch_name && { branch_name: review.branch_name }) });
    });
  }

  return <>
    {changes.same_code && <Notice>{t("followUp:sameCode")}</Notice>}
    {changes.other_project && <Notice tone="danger">{t("followUp:otherProject")}</Notice>}
    {!changes.other_project && changes.mostly_new && <Notice>{t("followUp:mostlyNew")}</Notice>}
    {!changes.known && <Notice><p>{t("followUp:unknownBase")}</p>
      {canScan && review.base_task_id && !review.base_review_id && <div className="mt-2"><FileInput id="follow-base-zip" label={t("followUp:giveBaseZip")} disabled={busy} onFile={file => void giveBase(file)} /></div>}
    </Notice>}
    <div className="space-y-4 px-4 py-5">
      <h3 className="text-base font-semibold">{t("followUp:previewTitle")}</h3>
      <Facts items={[
        { label: t("followUp:toCheck"), value: review.items.length },
        ...(changes.known ? [
          { label: t("followUp:modified"), value: changes.modified?.length ?? 0 }, { label: t("followUp:added"), value: changes.added?.length ?? 0 },
          { label: t("followUp:deleted"), value: changes.deleted?.length ?? 0 },
          ...(changes.moved?.length ? [{ label: t("followUp:moved"), value: changes.moved.length }] : []),
        ] : []),
      ]} />
      <Names title={t("followUp:routes")} values={(changes.routes_added ?? []).map(route => `${route.label}  (${route.file})`)} />
      <Names title={t("followUp:routesRemoved")} values={(changes.routes_removed ?? []).map(route => `${route.label}  (${route.file})`)} />
      <Names title={t("followUp:libraries")} values={(changes.dependencies ?? []).map(item => `${item.name}  ${item.before ?? t("followUp:absent")} → ${item.after ?? t("followUp:absent")}`)} />
      {files.length > 0 && <details><summary className="w-fit cursor-pointer text-sm font-medium hover:underline">{t("followUp:seeFiles")}</summary>
        <ul className="mt-2 max-h-64 space-y-0.5 overflow-y-auto font-mono text-xs">{files.map(path => <li key={path} className="break-all">{path}</li>)}</ul></details>}
    </div>
    {canScan && changes.same_code && <div className="border-t border-border px-4 py-4"><Button disabled={busy} onClick={discard}>{t("followUp:chooseAgain")}</Button></div>}
    {canScan && !changes.same_code && <form className="space-y-5 border-t border-border px-4 py-5" onSubmit={event => {
      event.preventDefault();
      void act(() => startFixReview(review.id, { mode, sandbox_scope: scope, ...(Number(budget) > 0 && { token_budget: Number(budget) }) }));
    }}>
      <fieldset className="space-y-2" disabled={busy}>
        <legend className="mb-2 text-sm font-semibold">{t("followUp:whatToCheck")}</legend>
        {(["both", "fixes", "new"] as const).map(value => <label key={value} className="flex w-fit items-center gap-2 text-sm has-[:disabled]:text-muted-foreground">
          <input type="radio" name="follow-mode" value={value} checked={mode === value} onChange={() => setMode(value)} className="accent-primary"
            disabled={(value !== "fixes" && !changes.known) || (value === "fixes" && nothingOld)} />{t(`followUp:mode_${value}`)}</label>)}
      </fieldset>
      <div className="flex flex-wrap gap-x-6 gap-y-4">
        <div className="space-y-1.5"><Label htmlFor="follow-scope">{t("followUp:replay")}</Label>
          <FilterSelect id="follow-scope" className="block" value={scope} disabled={busy} onChange={event => setScope(event.target.value as SandboxScope)}>
            {(["high", "all", "none", "off"] as const).map(value => <option key={value} value={value}>{t(`followUp:scope_${value}`)}</option>)}
          </FilterSelect></div>
        <div className="space-y-1.5"><Label htmlFor="follow-budget">{t("followUp:budget")}</Label>
          <Input id="follow-budget" type="number" min={1000} max={200000000} className="w-48" value={budget} disabled={busy} onChange={event => setBudget(event.target.value)} />
          <p className="text-xs text-muted-foreground">{t("followUp:budgetHint")}</p></div>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={busy}><Play />{t("followUp:launch")}</Button>
        <Button type="button" variant="outline" disabled={busy} onClick={discard}>{t("followUp:cancel")}</Button>
      </div>
    </form>}
  </>;
}

function Badge({ kind }: { kind: Filter }) {
  const { t } = useTranslation();
  return <span className={cn(badges[kind], "shrink-0")}>{t(kind === "unchecked" ? "followUp:item_failed" : `followUp:one_${kind}`)}</span>;
}

function Row({ open, toggle, title, severity, where, badge, children }: {
  open: boolean; toggle: () => void; title: string; severity: string; where: string; badge: ReactNode; children: ReactNode;
}) {
  return <li className="border-b border-border last:border-b-0">
    <button type="button" aria-expanded={open} onClick={toggle} className="flex w-full items-start gap-3 px-4 py-3 text-left hover:bg-muted/40 focus-visible:outline-none focus-visible:shadow-focus">
      <ChevronDown aria-hidden="true" className={cn("mt-1 size-4 shrink-0 text-muted-foreground transition-transform motion-reduce:transition-none", !open && "-rotate-90")} />
      <span className="min-w-0 flex-1"><span className="block break-words text-sm font-semibold">{title}</span>
        <span className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1"><Severity value={severity} /><span className="break-all font-mono text-xs text-muted-foreground">{where}</span></span></span>
      {badge}
    </button>
    {open && <div className="space-y-4 px-4 pb-5 pl-11 max-sm:pl-4">{children}</div>}
  </li>;
}

function Block({ title, children }: { title: string; children: ReactNode }) {
  return <section className="min-w-0"><h4 className="mb-1 text-sm font-semibold">{title}</h4>{children}</section>;
}

const prose = "max-w-[78ch] whitespace-pre-wrap break-words text-sm leading-relaxed";

function ItemDetail({ item, canTriage, canScan, locked, save, retry }: {
  item: FixReviewItem; canTriage: boolean; canScan: boolean; locked: boolean;
  save: (verdict: FixVerdict | null, comment: string) => Promise<boolean>; retry: () => void;
}) {
  const { t } = useTranslation();
  const [editing, setEditing] = useState(false);
  const [choice, setChoice] = useState<FixVerdict>(item.final_verdict ?? "needs_review");
  const [comment, setComment] = useState(item.manual_comment ?? "");
  const [missing, setMissing] = useState(false);
  const [saving, setSaving] = useState(false);
  const known = item.notes.filter(note => note !== "second_check_agrees");

  async function submit(verdict: FixVerdict | null) {
    if (verdict && !comment.trim()) { setMissing(true); return; }
    setSaving(true);
    if (await save(verdict, comment.trim())) setEditing(false);
    setSaving(false);
  }

  return <>
    {item.reasoning && <p className={prose}>{item.reasoning}</p>}
    {!item.verdict && item.error_message && <p className="text-sm text-destructive">{item.error_message}</p>}
    {item.method && <p className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-muted-foreground">
      <span className="flex items-center gap-1.5">{item.method === "test" && <FlaskConical className="size-4" aria-hidden="true" />}{t(`followUp:method_${item.method}`)}</span>
      {item.notes.includes("second_check_agrees") && <span className="flex items-center gap-1.5"><Check className="size-4" aria-hidden="true" />{t("followUp:note_second_check_agrees")}</span>}
    </p>}
    {known.length > 0 && <ul className="max-w-[78ch] space-y-1 bg-amber-500/10 px-3 py-2 text-sm">{known.map(note => <li key={note}>{t(`followUp:note_${note}`, { defaultValue: note })}</li>)}</ul>}
    {item.remaining.length > 0 && item.final_verdict !== "fixed" && <Block title={t("followUp:stillOpen")}>
      <ul className="list-disc space-y-0.5 pl-5 text-sm">{item.remaining.map(path => <li key={path} className="break-words">{path}</li>)}</ul></Block>}
    {(item.code || item.evidence.length > 0) && <div className="grid grid-cols-[minmax(0,1fr)] gap-4 xl:grid-cols-[repeat(2,minmax(0,1fr))]">
      {item.code && <Block title={t("followUp:before")}><p className="mb-1 break-all font-mono text-xs text-muted-foreground">{place(item.file, item.code_line ?? item.line)}</p>
        <EvidenceCode code={item.code} start={item.code_line ?? item.line ?? 1} /></Block>}
      {item.evidence.length > 0 && <Block title={t("followUp:now")}><div className="space-y-2">{item.evidence.map((proof, index) => <div key={index}>
        <p className="mb-1 break-all font-mono text-xs text-muted-foreground">{place(proof.file, proof.line)}</p><EvidenceCode code={proof.code} start={proof.line} /></div>)}</div></Block>}
    </div>}
    {item.test_output && <details><summary className="w-fit cursor-pointer text-sm font-medium hover:underline">{t("followUp:testOutput")}</summary>
      <pre className="mt-2 max-h-60 overflow-auto whitespace-pre-wrap break-all bg-muted p-3 text-xs">{item.test_output}</pre></details>}
    {item.suggestion && item.final_verdict !== "fixed" && <Block title={t("followUp:howToFix")}><p className={prose}>{item.suggestion}</p></Block>}
    {item.manual_verdict && <div className="max-w-[78ch] bg-muted px-3 py-2 text-sm">
      <p className="font-semibold">{t("followUp:manual", { ai: t(item.verdict ? `followUp:one_${item.verdict}` : "followUp:item_failed"), who: item.manual_by, human: t(`followUp:one_${item.manual_verdict}`) })}</p>
      <p className="whitespace-pre-wrap break-words">{item.manual_comment}</p></div>}
    {editing ? <form className="max-w-xl space-y-3 border border-border p-3" onSubmit={event => { event.preventDefault(); void submit(choice); }}>
      <FilterSelect aria-label={t("followUp:changeStatus")} value={choice} disabled={saving} onChange={event => setChoice(event.target.value as FixVerdict)}>
        {verdicts.map(value => <option key={value} value={value}>{t(`followUp:one_${value}`)}</option>)}</FilterSelect>
      <div className="space-y-1.5"><Label htmlFor={`why-${item.id}`}>{t("followUp:comment")}</Label>
        <Textarea id={`why-${item.id}`} rows={2} maxLength={4000} value={comment} disabled={saving} aria-invalid={missing} onChange={event => { setComment(event.target.value); setMissing(false); }} />
        {missing && <p role="alert" className="text-sm text-destructive">{t("followUp:commentRequired")}</p>}</div>
      <div className="flex flex-wrap gap-2"><Button type="submit" size="sm" disabled={saving}>{t("followUp:save")}</Button>
        {item.manual_verdict && <Button type="button" size="sm" variant="outline" disabled={saving} onClick={() => void submit(null)}>{t("followUp:backToAi")}</Button>}
        <Button type="button" size="sm" variant="outline" disabled={saving} onClick={() => setEditing(false)}>{t("followUp:cancel")}</Button></div>
    </form> : <div className="flex flex-wrap gap-2">
      {canTriage && <Button size="sm" variant="outline" onClick={() => setEditing(true)}>{t("followUp:changeStatus")}</Button>}
      {canScan && !locked && <Button size="sm" variant="outline" onClick={retry}><RotateCcw />{t("followUp:retry")}</Button>}
    </div>}
  </>;
}

function NewFlaw({ finding, open, toggle }: { finding: NewFinding; open: boolean; toggle: () => void }) {
  const { t } = useTranslation();
  return <Row open={open} toggle={toggle} title={finding.title} severity={finding.severity} where={place(finding.file, finding.line)} badge={<Badge kind="new" />}>
    {finding.description && <p className={prose}>{finding.description}</p>}
    {finding.code && <EvidenceCode code={finding.code} start={finding.line ?? 1} />}
    {finding.suggestion && <Block title={t("followUp:howToFix")}><p className={prose}>{finding.suggestion}</p></Block>}
  </Row>;
}

function Results({ review, caps, busy, act, reload }: {
  review: FixReview; caps: Capabilities; busy: boolean; act: (work: () => Promise<FixReview>) => Promise<boolean>; reload: () => Promise<void>;
}) {
  const { t } = useTranslation();
  const [filter, setFilter] = useState<Filter | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const running = review.status === "running";
  const { counts } = review;
  const checksFixes = review.mode !== "new", checksNew = review.mode !== "fixes";
  const done = review.items.filter(item => item.status === "done" || item.status === "failed").length;
  const missing = !running && ((checksFixes && counts.unchecked > 0) || review.status !== "completed" || review.warnings.includes("new_code_incomplete"));
  const cards: Filter[] = [...(checksFixes ? verdicts : []), ...(checksFixes && counts.unchecked ? ["unchecked" as const] : []), ...(checksNew ? ["new" as const] : [])];
  const shown = review.items.filter(item => checksFixes && (!filter || (filter === "unchecked" ? !item.final_verdict : item.final_verdict === filter)));

  async function save(item: FixReviewItem, verdict: FixVerdict | null, comment: string) {
    try {
      await setFixVerdict(review.id, item.id, verdict, comment);
      await reload();
      return true;
    } catch (error) {
      toast.error(reason(error) || t("followUp:actionFailed"));
      return false;
    }
  }

  return <>
    <QueueNotice place={review.queue} />
    {running && !review.queue && <div className="space-y-2 border-b border-border px-4 py-4" role="status">
      <p className="text-sm font-semibold">{checksFixes && done < review.items.length ? t("followUp:progress", { done, total: review.items.length }) : t("followUp:auditingNew")}</p>
      {checksFixes && <Progress className="h-2 max-w-xl" value={100 * done / (review.items.length || 1)} aria-label={t("followUp:progress", { done, total: review.items.length })} />}
    </div>}
    {review.status === "failed" && <Notice tone="danger"><p className="font-semibold">{t("followUp:failedTitle")}</p><p>{review.error_message}</p></Notice>}
    {review.status === "cancelled" && <Notice tone="info">{t("followUp:stopped")}</Notice>}
    {review.warnings.map(code => <Notice key={code}>{t(`followUp:warn_${code}`, { defaultValue: code })}</Notice>)}
    <div className="flex flex-wrap items-center gap-2 border-b border-border px-4 py-3">
      {!running && review.started_at && <Button size="sm" variant="outline" disabled={busy} onClick={() => void downloadFixReport(review).catch(() => toast.error(t("followUp:actionFailed")))}><Download />{t("followUp:pdf")}</Button>}
      {missing && caps.can_scan && <Button size="sm" disabled={busy} onClick={() => void act(() => resumeFixReview(review.id))}><Play />{t("followUp:resume")}</Button>}
      {running && caps.can_scan && <Button size="sm" variant="outline" disabled={busy} onClick={() => void act(() => cancelFixReview(review.id))}><Square />{t("followUp:stop")}</Button>}
      {review.audit_task_id && <Link to={`/agent-audit/${review.audit_task_id}`} className="text-sm font-medium underline underline-offset-2">{t("followUp:openAudit")}</Link>}
      <span className="ml-auto text-xs tabular-nums text-muted-foreground">{t("followUp:tokens")} : {review.tokens_used.toLocaleString(uiLocale())}{review.model_name && `, ${t("aiModel:usedForAudit")} : ${review.model_name}`}</span>
    </div>
    <div className="grid grid-cols-2 gap-2 p-4 sm:grid-cols-[repeat(auto-fit,minmax(8.5rem,1fr))]">
      {cards.map(kind => <button key={kind} type="button" aria-pressed={filter === kind} onClick={() => setFilter(filter === kind ? null : kind)}
        className={cn("rounded-sm border px-4 py-3 text-left focus-visible:outline-none focus-visible:shadow-focus", tones[kind], filter === kind ? "border-current" : "border-transparent hover:border-current/40")}>
        <span className="block text-2xl font-semibold tabular-nums">{counts[kind]}</span>{" "}<span className="text-sm">{t(`followUp:${kind}`)}</span></button>)}
    </div>
    {checksFixes && filter !== "new" && <section aria-label={t("followUp:fixesTitle")}>
      <h3 className="flex items-center justify-between border-y border-border bg-muted/40 px-4 py-2 text-sm font-semibold">{t("followUp:fixesTitle")}
        {filter && <button type="button" className="font-medium underline underline-offset-2" onClick={() => setFilter(null)}>{t("followUp:showAll")}</button>}</h3>
      {shown.length ? <ul>{shown.map(item => <Row key={item.id} open={open === item.id} toggle={() => setOpen(open === item.id ? null : item.id)}
        title={item.title} severity={item.severity} where={place(item.file, item.line)}
        badge={<span className="flex shrink-0 flex-col items-end gap-1">
          {item.final_verdict ? <Badge kind={item.final_verdict} /> : <span className={item.status === "running" ? "cyber-badge-info" : "cyber-badge-muted"}>{t(`followUp:item_${item.status === "done" ? "failed" : item.status}`)}</span>}
          {item.regression && item.final_verdict === "still_present" && <span className="text-xs font-semibold text-destructive">{t("followUp:regression")}</span>}</span>}>
        <ItemDetail key={`${item.id}-${item.manual_at}-${item.verdict}`} item={item} canTriage={caps.can_triage} canScan={caps.can_scan} locked={running || busy}
          save={(verdict, comment) => save(item, verdict, comment)} retry={() => void act(() => retryFixItem(review.id, item.id))} />
      </Row>)}</ul> : <EmptyRow title={t("followUp:noneInFilter")} />}
    </section>}
    {checksNew && (!filter || filter === "new") && <section aria-label={t("followUp:newTitle")}>
      <h3 className="flex items-center justify-between border-y border-border bg-muted/40 px-4 py-2 text-sm font-semibold">{t("followUp:newTitle")}
        {filter && <button type="button" className="font-medium underline underline-offset-2" onClick={() => setFilter(null)}>{t("followUp:showAll")}</button>}</h3>
      {review.new_findings.length ? <ul>{review.new_findings.map(finding => <NewFlaw key={finding.id} finding={finding} open={open === finding.id} toggle={() => setOpen(open === finding.id ? null : finding.id)} />)}</ul>
        : <EmptyRow title={t(running ? (review.audit_status ? "followUp:auditingNew" : "followUp:item_pending") : review.status === "completed" ? "followUp:noNew" : "followUp:item_failed")} />}
    </section>}
  </>;
}

export function ProjectFollowUpTab({ project, caps, agentTasks }: { project: Project; caps: Capabilities; agentTasks: AgentTask[] }) {
  const { t } = useTranslation();
  const [reviews, setReviews] = useState<FixReviewSummary[] | null>(null);
  const [review, setReview] = useState<FixReview | null>(null);
  const [creating, setCreating] = useState(false);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);
  const selected = useRef<string | null>(null);

  const show = useCallback(async (id: string) => {
    selected.current = id;
    const loaded = await getFixReview(id);
    // Une réponse en retard ne doit pas remplacer le suivi choisi entre-temps.
    if (selected.current === id) setReview(loaded);
  }, []);

  const load = useCallback(async () => {
    try {
      const list = await listFixReviews(project.id);
      setReviews(list);
      setFailed(false);
      const target = list.find(item => item.id === selected.current) ?? list[0];
      if (target) await show(target.id);
      else { selected.current = null; setReview(null); }
    } catch { setFailed(true); }
  }, [project.id, show]);

  useEffect(() => { void load(); }, [load]);

  const active = review?.status === "preparing" || review?.status === "running";
  useEffect(() => {
    if (!active || !review) return;
    const timer = window.setInterval(() => { void show(review.id).catch(() => undefined); }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [active, review?.id, show]);

  // La liste des versions suit la fin d'un suivi : le bouton pour en lancer un autre revient tout seul.
  const wasActive = useRef(false);
  useEffect(() => {
    if (wasActive.current && !active) void load();
    wasActive.current = active;
  }, [active, load]);

  async function act(work: () => Promise<FixReview>) {
    setBusy(true);
    try {
      const next = await work();
      selected.current = next.id;
      setReview(next);
      setCreating(false);
      void load();
      return true;
    } catch (error) {
      toast.error(reason(error) || t("followUp:actionFailed"));
      if (selected.current) void show(selected.current).catch(() => undefined);
      return false;
    } finally { setBusy(false); }
  }

  /** Un aperçu jamais lancé n'a pas de résultat à garder : on revient au choix des versions. */
  async function discard(id: string) {
    setBusy(true);
    try {
      await deleteFixReview(id);
      selected.current = null;
      setCreating(true);
      await load();
    } catch (error) { toast.error(reason(error) || t("followUp:actionFailed")); } finally { setBusy(false); }
  }

  async function remove(id: string) {
    if (!window.confirm(t("followUp:confirmRemove"))) return;
    setBusy(true);
    try {
      await deleteFixReview(id);
      selected.current = null;
      await load();
    } catch (error) { toast.error(reason(error) || t("followUp:actionFailed")); } finally { setBusy(false); }
  }

  const tasks = agentTasks.filter(task => task.status === "completed" && !(task.audit_scope as { fix_review_id?: string } | null | undefined)?.fix_review_id);
  const opened = reviews?.some(item => ["preparing", "ready", "running"].includes(item.status));
  const canCreate = caps.can_scan && tasks.length > 0 && !opened && !creating;

  if (failed && !reviews) return <Panel title={t("followUp:title")}><EmptyRow title={t("followUp:loadFailed")} action={<Button variant="outline" onClick={() => void load()}>{t("common:retry")}</Button>} /></Panel>;
  if (!reviews) return <Panel title={t("followUp:title")}><p role="status" className="px-4 py-8 text-center text-sm text-muted-foreground">{t("common:uiLoading")}</p></Panel>;

  return <Panel title={t("followUp:title")} tools={<>
    {review && !active && review.status !== "ready" && caps.can_scan && !creating && <Button size="sm" variant="ghost" disabled={busy} aria-label={t("followUp:remove")} title={t("followUp:remove")} onClick={() => void remove(review.id)}><Trash2 /></Button>}
    {canCreate && reviews.length > 0 && <Button size="sm" onClick={() => setCreating(true)}>{t("followUp:newReview")}</Button>}
  </>}>
    {reviews.length > 1 && !creating && <nav aria-label={t("followUp:history")} className="flex gap-1.5 overflow-x-auto border-b border-border px-4 py-2.5">
      {reviews.map(item => <button key={item.id} type="button" aria-current={item.id === review?.id ? "true" : undefined} onClick={() => void show(item.id).catch(() => toast.error(t("followUp:loadFailed")))}
        className={cn("shrink-0 rounded-sm border px-3 py-1.5 text-left text-sm focus-visible:outline-none focus-visible:shadow-focus", item.id === review?.id ? "border-primary bg-primary/10" : "border-border hover:bg-muted")}>
        <span className="block font-semibold">{t("followUp:version", { before: item.number - 1, now: item.number })}</span>
        <span className="text-xs text-muted-foreground">{day(item.created_at)}</span></button>)}
    </nav>}
    {creating || (!reviews.length && caps.can_scan && tasks.length > 0) ? <>
      <p className="px-4 pt-4 text-sm text-muted-foreground">{t("followUp:intro")}</p>
      <NewReview project={project} caps={caps} tasks={tasks} reviews={reviews} onCreated={created => void act(async () => created)} onClose={creating ? () => setCreating(false) : undefined} />
    </> : !review ? <EmptyRow title={t("followUp:empty")} hint={t(tasks.length ? "followUp:intro" : "followUp:needAudit")} />
      : review.status === "preparing" ? <div role="status" className="px-4 py-10 text-center text-sm"><div className="loading-spinner mx-auto mb-3" /><p className="font-semibold">{t("followUp:preparing")}</p><p className="mt-1 text-muted-foreground">{t("followUp:noAi")}</p></div>
      : review.status === "ready" ? <Preview key={review.id} review={review} canScan={caps.can_scan} busy={busy} act={act} discard={() => void discard(review.id)} />
      : !review.started_at ? <Notice tone={review.status === "failed" ? "danger" : "info"}>{review.status === "failed" ? <><p className="font-semibold">{t("followUp:prepareFailed")}</p><p>{review.error_message}</p></> : t("followUp:stopped")}</Notice>
      : <Results key={review.id} review={review} caps={caps} busy={busy} act={act} reload={load} />}
  </Panel>;
}
