import { useTranslation } from "react-i18next";
import type { AgentTask } from "@/shared/api/agentTasks";
import { uiLocale } from "@/i18n";
import { severityColumns } from "@/components/audit/AuditTable";
import { cn } from "@/shared/utils/utils";
import { SEVERITY_COLORS } from "../constants";
import { elapsedTime, isV2Task } from "../workbench";

/** L'essentiel en une bande : combien de failles, à quel point c'est grave, et ce qui a vraiment été lu. */
export function AuditSummary({ task, running }: { task: AgentTask; running: boolean }) {
  const { t: translate } = useTranslation();
  const facts = [
    task.security_score != null && { label: translate("common:securityScore"), value: `${Math.round(task.security_score)} / 100` },
    running && { label: translate("common:auditProgress"), value: `${Math.round(task.progress_percentage || 0)} %` },
    task.analyzed_files > 0 && { label: translate("agent:filesRead"), value: task.analyzed_files.toLocaleString(uiLocale()) },
    isV2Task(task) && task.slices_total > 0 && { label: translate("agent:partsDone"), value: `${task.slices_completed} / ${task.slices_total}` },
    !running && task.completed_at && { label: translate("agent:elapsedTime"), value: elapsedTime(task, Date.now()) },
  ].filter(fact => !!fact);
  return <section aria-label={translate("common:auditProgress")} className="mb-4 flex flex-wrap items-stretch border border-border bg-card">
    <dl className="flex min-w-72 flex-[1_1_18rem]">
      {severityColumns.map(([field, level, label]) => <div key={level} className={cn("min-w-0 flex-1 px-3 py-2", task[field] > 0 ? SEVERITY_COLORS[level] : "text-muted-foreground")}>
        <dd className="text-2xl font-semibold leading-tight tabular-nums">{task[field] ?? 0}</dd>
        <dt className="truncate text-sm">{translate(label)}</dt>
      </div>)}
    </dl>
    <dl className="flex flex-[1_1_20rem] flex-wrap items-center gap-x-6 gap-y-1 border-border px-4 py-2 sm:border-l">
      {facts.map(({ label, value }) => <div key={label}>
        <dt className="text-xs text-muted-foreground">{label}</dt>
        <dd className="text-base font-semibold tabular-nums">{value}</dd>
      </div>)}
    </dl>
  </section>;
}
