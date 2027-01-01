import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { uiLocale } from "@/i18n";
import { useQueueText } from "./QueueNotice";
import { auditStatus, type AgentTask } from "@/shared/api/agentTasks";
import type { AuditTask, UnifiedTask } from "@/shared/types";
import { severityClass } from "./severity";
import { cn } from "@/shared/utils/utils";

export const runningStatuses = ["running", "initializing", "planning", "indexing", "analyzing", "verifying", "reporting"];

const states: Record<string, [string, string]> = {
  completed: ["cyber-badge-success", "common:complete"],
  incomplete: ["cyber-badge-warning", "common:incomplete"],
  failed: ["cyber-badge-danger", "common:failed"],
  cancelled: ["cyber-badge-muted", "common:cancelled"],
  paused: ["cyber-badge-warning", "common:paused"],
};

export function TaskState({ status, className }: { status: string; className?: string }) {
  const { t } = useTranslation();
  const [style, label] = runningStatuses.includes(status) ? ["cyber-badge-info", "common:running"]
    : states[status] ?? ["cyber-badge-muted", "common:pending"];
  return <span className={cn(style, className)}>{t(label)}</span>;
}

export const severityColumns = [
  ["critical_count", "critical", "common:critical"], ["high_count", "high", "common:high"],
  ["medium_count", "medium", "common:medium"], ["low_count", "low", "common:low"],
] as const;

export type SeverityTotals = Record<typeof severityColumns[number][0], number>;

export function SeverityHeads() {
  const { t } = useTranslation();
  return <>{severityColumns.map(([, level, label]) => <th key={level} scope="col" className="sev-col">
    <span className="max-sm:sr-only">{t(label)}</span><span aria-hidden="true" className="sm:hidden">{t(label).charAt(0)}</span>
  </th>)}</>;
}

/** Une colonne par gravité : les chiffres s'alignent et se comparent d'une ligne à l'autre. */
export function SeverityCells({ counts }: { counts: SeverityTotals }) {
  return <>{severityColumns.map(([field, level]) => <td key={level} className="sev-col">
    <span className={cn("sev-count", counts[field] > 0 ? severityClass(level) : "text-muted-foreground/70")}>{counts[field] ?? 0}</span>
  </td>)}</>;
}

export default function AuditTable({ tasks, loading, detailed = false, actions, empty }: {
  tasks: UnifiedTask[]; loading: boolean; detailed?: boolean; actions?: (item: UnifiedTask) => ReactNode; empty?: ReactNode;
}) {
  const { t } = useTranslation();
  const queueText = useQueueText();
  if (!tasks.length) return empty && !loading ? empty : <p className="px-4 py-8 text-center text-sm text-muted-foreground">
    {t(loading ? "common:uiLoading" : "dashboard:noTasksYet")}
  </p>;

  const mixed = tasks.some(item => item.kind === "agent") && tasks.some(item => item.kind === "audit");
  return <div className="overflow-x-auto">
    <table className="cyber-table">
      <thead><tr>
        <th scope="col">{t("common:auditName")}</th>
        <th scope="col" className="max-sm:hidden">{t("common:status")}</th>
        {tasks.some(item => item.kind === "agent") ? <SeverityHeads /> : <th scope="col" className="!text-center" colSpan={4}>{t("common:issuesFound")}</th>}
        <th scope="col" className="!text-right">{t("common:score")}</th>
        {detailed && <><th scope="col" className="!text-right max-lg:hidden">{t("common:files")}</th><th scope="col" className="!text-right max-xl:hidden">Tokens</th></>}
        <th scope="col" className="!text-right max-md:hidden">{t("common:started")}</th>
        {actions && <th scope="col"><span className="sr-only">{t("auth:actions")}</span></th>}
      </tr></thead>
      <tbody>{tasks.map(item => {
        const agent = item.kind === "agent" ? item.task as AgentTask : null;
        const file = agent ? null : item.task as AuditTask;
        const { task } = item;
        const type = t(agent ? "common:byAgents" : file?.task_type === "instant" ? "common:codeSnippet" : "common:fileByFile");
        const name = (agent ? agent.name : file?.project?.name) || type;
        // Une reprise qui attend son tour est déjà marquée « en cours » côté serveur.
        const state = task.queue ? "pending" : agent ? auditStatus(agent) : task.status;
        const running = !task.queue && runningStatuses.includes(task.status);
        const score = agent?.security_score ?? task.quality_score;
        return <tr key={`${item.kind}-${task.id}`}>
          <td className="max-w-96 max-sm:max-w-32">
            <Link to={agent ? `/agent-audit/${task.id}` : `/tasks/${task.id}`} className="row-link" title={name}>{name}</Link>
            {mixed && <span className="block text-xs text-muted-foreground">{type}</span>}
            <TaskState status={state} className="sm:hidden" />
          </td>
          <td className="max-sm:hidden">
            <TaskState status={state} />
            {task.queue && task.queue.ahead > 0 && <span className="ml-2 text-xs text-muted-foreground" title={queueText(task.queue)}>{t("load:before", { count: task.queue.ahead })}</span>}
            {running && agent && <span className="ml-2 text-xs tabular-nums text-muted-foreground">{Math.round(agent.progress_percentage || 0)} %</span>}
          </td>
          {agent ? <SeverityCells counts={agent} /> : <td colSpan={4} className="text-center text-muted-foreground">
            {t("common:issueTotal", { count: file?.issues_count ?? 0 })}
          </td>}
          <td className="text-right font-semibold tabular-nums">{task.status === "completed" && score > 0 ? Math.round(score) : "—"}</td>
          {detailed && <>
            <td className="text-right tabular-nums max-lg:hidden">{(task.total_files || 0).toLocaleString(uiLocale())}</td>
            <td className="text-right tabular-nums max-xl:hidden">{agent?.tokens_used ? agent.tokens_used.toLocaleString(uiLocale(), { notation: "compact", maximumFractionDigits: 1 }) : "—"}</td>
          </>}
          <td className="whitespace-nowrap text-right tabular-nums text-muted-foreground max-md:hidden">
            {new Date(task.created_at).toLocaleString(uiLocale(), { dateStyle: "short", timeStyle: "short" })}
          </td>
          {actions && <td><div className="flex items-center justify-end gap-1">{actions(item)}</div></td>}
        </tr>;
      })}</tbody>
    </table>
  </div>;
}
