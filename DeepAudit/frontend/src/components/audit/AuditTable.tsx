import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { uiLocale } from "@/i18n";
import type { AgentTask } from "@/shared/api/agentTasks";
import type { AuditTask, UnifiedTask } from "@/shared/types";

export const runningStatuses = ["running", "initializing", "planning", "indexing", "analyzing", "verifying", "reporting"];

const states: Record<string, [string, string]> = {
  completed: ["cyber-badge-success", "common:complete"],
  failed: ["cyber-badge-danger", "common:failed"],
  cancelled: ["cyber-badge-muted", "common:cancelled"],
  paused: ["cyber-badge-warning", "common:paused"],
};

export function TaskState({ status }: { status: string }) {
  const { t: translate } = useTranslation();
  const [style, label] = runningStatuses.includes(status) ? ["cyber-badge-info", "common:running"]
    : states[status] ?? ["cyber-badge-muted", "common:pending"];
  return <span className={style}>{translate(label)}</span>;
}

const levels = [
  ["critical_count", "critical", "common:critical"], ["high_count", "high", "common:high"],
  ["medium_count", "medium", "common:medium"], ["low_count", "low", "common:low"],
] as const;

export function SeverityCounts({ task }: { task: AgentTask }) {
  const { t: translate } = useTranslation();
  const present = levels.filter(([field]) => task[field] > 0);
  if (!present.length) return <span className="text-muted-foreground">0</span>;
  return <ul className="flex flex-wrap gap-1">
    {present.map(([field, level, label]) => <li key={field} className={`severity-${level} whitespace-nowrap px-1.5 py-0.5 text-xs`}>
      {translate(label)} <span className="tabular-nums">{task[field]}</span>
    </li>)}
  </ul>;
}

export default function AuditTable({ tasks, loading }: { tasks: UnifiedTask[]; loading: boolean }) {
  const { t: translate } = useTranslation();
  if (!tasks.length) return <p className="px-4 py-8 text-center text-sm text-muted-foreground">
    {translate(loading ? "common:uiLoading" : "dashboard:noTasksYet")}
  </p>;

  return <div className="overflow-x-auto">
    <table className="cyber-table">
      <thead><tr>
        <th>{translate("common:project")}</th>
        <th>{translate("common:status")}</th>
        <th>{translate("common:severityBreakdown")}</th>
        <th className="!text-right">{translate("common:score")}</th>
        <th className="!text-right">{translate("common:started")}</th>
      </tr></thead>
      <tbody>{tasks.map(({ kind, task }) => {
        const agent = kind === "agent";
        const name = (agent ? (task as AgentTask).name : (task as AuditTask).project?.name) || translate("common:unknownProject");
        return <tr key={`${kind}-${task.id}`}>
          <td className="min-w-44 max-w-96">
            <Link to={agent ? `/agent-audit/${task.id}` : `/tasks/${task.id}`} className="block truncate font-semibold text-primary hover:underline" title={name}>{name}</Link>
          </td>
          <td><TaskState status={task.status} /></td>
          <td className="min-w-40">{agent ? <SeverityCounts task={task as AgentTask} /> : (task as AuditTask).issues_count ?? 0}</td>
          <td className="text-right tabular-nums">{task.quality_score > 0 ? task.quality_score.toFixed(1) : "—"}</td>
          <td className="whitespace-nowrap text-right tabular-nums text-muted-foreground">
            {new Date(task.created_at).toLocaleString(uiLocale(), { dateStyle: "short", timeStyle: "short" })}
          </td>
        </tr>;
      })}</tbody>
    </table>
  </div>;
}
