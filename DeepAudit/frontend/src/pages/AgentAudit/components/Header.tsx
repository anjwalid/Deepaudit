import { useTranslation } from "react-i18next";
import { ArrowLeft, Download, Loader2, Plus, RotateCcw, Square } from "lucide-react";
import { Link } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { auditStatus } from "@/shared/api/agentTasks";
import { isV2Task } from "../workbench";
import { formatTitle } from "../utils";
import type { HeaderProps } from "../types";
import { StatusBadge } from "./StatusBadge";

const control = "shrink-0";

export function Header({ task, isRunning, canCancel, isCancelling, onCancel, canResume, isResuming, onResume, onExport, onNewAudit }: HeaderProps) {
  const { t: translate } = useTranslation();
  if (!task) return null;
  const v2 = isV2Task(task);
  const engineLabel = { standard: translate("agent:standardEngine"), deep_joern: "Joern", deep_codeql: "CodeQL" }[task.engine_mode];
  const name = formatTitle(task.name || "") || task.id.slice(0, 8);
  return <header className="relative flex min-h-14 shrink-0 flex-wrap items-center justify-between gap-x-3 gap-y-2 border-b border-border bg-card px-4 py-2 lg:flex-nowrap lg:px-5">
    <div className="flex min-w-0 basis-full items-center gap-2.5 lg:flex-1">
      <Link to="/audit-tasks" aria-label={translate("agent:backToAuditTasks")} title={translate("agent:backToAuditTasks")} className="grid size-7 shrink-0 place-items-center rounded-md text-muted-foreground hover:bg-muted hover:text-foreground">
        <ArrowLeft className="size-4" />
      </Link>
      <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-2 gap-y-1 lg:flex-nowrap">
        <h1 className="min-w-0 truncate text-base font-semibold" title={name}>{name}</h1>
        <StatusBadge status={auditStatus(task)} size="sm" />
        <span className="shrink-0 text-xs text-muted-foreground">{v2
          ? `${engineLabel} / ${task.target_files?.length ? translate("agent:targetedDeepScanFiles", { length: task.target_files.length }) : translate("agent:fullRepositoryDeepScan")}`
          : translate("agent:legacyV1RecordReadOnly")}</span>
      </div>
    </div>
    <div className="ml-auto flex min-w-0 flex-wrap items-center justify-end gap-1.5">
      {v2 && canResume && <Button size="sm" variant="outline" disabled={isResuming} onClick={onResume}
        className={control}>
        {isResuming ? <Loader2 className="motion-safe:animate-spin" /> : <RotateCcw />}{translate("agent:resumeFromCheckpoint")}
      </Button>}
      {v2 && canCancel && isRunning && <Button size="sm" variant="outline" disabled={isCancelling} onClick={onCancel}
        className={control}>
        {isCancelling ? <Loader2 className="motion-safe:animate-spin" /> : <Square />}{translate("agent:stopTask")}
      </Button>}
      <Button size="sm" variant="outline" onClick={onExport} className={control}>
        <Download />{translate("common:exportReport")}
      </Button>
      <Button size="sm" onClick={onNewAudit} className={control}><Plus />{translate("agent:newAudit")}</Button>
    </div>
  </header>;
}
