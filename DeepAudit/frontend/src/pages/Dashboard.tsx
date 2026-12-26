import { uiLocale } from "@/i18n";
import { useTranslation } from "react-i18next";
import { useAsync } from "@/shared/hooks/useAsync";
import { Button } from "@/components/ui/button";
import AuditTable, { runningStatuses, SeverityCells, SeverityHeads } from "@/components/audit/AuditTable";
import { EmptyRow, Facts, Panel } from "@/components/layout/Panel";
import {
  LineChart, Line,
  XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer
} from "recharts";
import { api } from "@/shared/config/database";
import type { UnifiedTask } from "@/shared/types";
import { Link } from "react-router-dom";
import { getRuleSets } from "@/shared/api/rules";
import { getPromptTemplates } from "@/shared/api/prompts";
import { getAgentTasks, type AgentTask } from "@/shared/api/agentTasks";

const issueTypes: Record<string, { name: string }> = {
  security: { name: "dashboard:securityIssues" },
  bug: { name: "dashboard:potentialBugs" },
  performance: { name: "dashboard:performanceIssues" },
  style: { name: "common:codeStyle" },
  maintainability: { name: "common:maintainability" },
};

const tooltipClassName = "bg-popover text-popover-foreground border border-border rounded-md px-3 py-2 shadow-md text-xs";

interface ChartTooltipProps<T> {
  active?: boolean;
  payload?: ReadonlyArray<{ payload?: T }>;
}

function QualityTrendTooltip({ active, payload }: ChartTooltipProps<{ date: string; score: number }>) {
  const { t: translate } = useTranslation();
  const point = payload?.[0]?.payload;
  if (!active || !point) return null;
  return (
    <div role="tooltip" className={tooltipClassName}>
      <time dateTime={point.date}>{new Date(point.date).toLocaleString(uiLocale())}</time>
      <p>{translate("dashboard:qualityScore")} <span className="font-semibold">{point.score.toFixed(1)}</span></p>
    </div>
  );
}

async function loadTaskActivity() {
  const [tasks, agents] = await Promise.all([
    api.getAuditTasks().catch(() => []),
    getAgentTasks({ limit: 100 }).catch(() => []),
  ]);
  const unified: UnifiedTask[] = [
    ...(Array.isArray(tasks) ? tasks : []).map(task => ({ kind: "audit" as const, task })),
    ...(Array.isArray(agents) ? agents : []).map(task => ({ kind: "agent" as const, task })),
  ];
  const qualityTrendData = unified.flatMap(({ task }) =>
    task.completed_at && task.quality_score > 0 ? [{ date: task.completed_at, score: task.quality_score }] : []
  ).sort((a, b) => Date.parse(a.date) - Date.parse(b.date)).slice(-6);
  const recentTasks = unified.sort((a, b) => Date.parse(b.task.created_at) - Date.parse(a.task.created_at)).slice(0, 10);
  const latestAudits = new Map<string, AgentTask>();
  for (const task of Array.isArray(agents) ? agents : []) {
    const known = latestAudits.get(task.project_id);
    if (task.status === "completed" && (!known || Date.parse(task.created_at) > Date.parse(known.created_at))) latestAudits.set(task.project_id, task);
  }
  return { recentTasks, qualityTrendData, latestAudits: [...latestAudits.values()] };
}

export default function Dashboard() {
  const { t: translate } = useTranslation();
  const { data: stats, loading: loadingStats } = useAsync(api.getProjectStats);
  const { data: projects } = useAsync(api.getProjects);
  const { data: activity, loading: loadingActivity } = useAsync(loadTaskActivity);
  const { data: distribution, loading: loadingDistribution } = useAsync(api.getTaskStats);
  const { data: ruleStats, loading: loadingRules } = useAsync(async () => {
    const { items } = await getRuleSets();
    return {
      total: items.reduce((sum, item) => sum + item.rules_count, 0),
      enabled: items.reduce((sum, item) => sum + item.enabled_rules_count, 0),
    };
  });
  const { data: templateStats, loading: loadingTemplates } = useAsync(async () => {
    const { items } = await getPromptTemplates();
    return { total: items.length, active: items.filter(item => item.is_active).length };
  });
  const recentTasks = activity?.recentTasks ?? [];
  const dateCounts = new Map<string, number>();
  const qualityTrendData = (activity?.qualityTrendData ?? []).map(point => {
    const day = new Date(point.date).toLocaleDateString(uiLocale(), { month: "short", day: "numeric" });
    const occurrence = (dateCounts.get(day) ?? 0) + 1;
    dateCounts.set(day, occurrence);
    return { ...point, axisLabel: occurrence === 1 ? day : `${day} #${occurrence}` };
  });
  const issueCounts = Object.entries(distribution?.issues_by_type ?? {}).filter(([, value]) => value > 0);
  const totalIssues = issueCounts.reduce((sum, [, value]) => sum + value, 0);
  const issueTypeData = issueCounts.map(([type, value]) => ({
    type,
    name: translate(issueTypes[type]?.name ?? type, { defaultValue: type }),
    value,
    percentage: Math.round(value * 100 / totalIssues),
  }));
  const pendingStat = loadingStats ? "—" : 0;

  const running = recentTasks.filter(({ task }) => runningStatuses.includes(task.status)).length;
  const projectNames = new Map((Array.isArray(projects) ? projects : []).map(project => [project.id, project.name]));
  const risks = [...(activity?.latestAudits ?? [])].sort((a, b) =>
    b.critical_count - a.critical_count || b.high_count - a.high_count || b.medium_count - a.medium_count || b.low_count - a.low_count).slice(0, 8);
  const facts = [
    { label: translate("dashboard:totalProjects"), value: stats?.total_projects ?? pendingStat, note: `${translate("common:active")} ${stats?.active_projects ?? pendingStat}` },
    { label: translate("common:auditTasks"), value: stats?.total_tasks ?? pendingStat, note: `${translate("dashboard:completed")} ${stats?.completed_tasks ?? pendingStat}` },
    { label: translate("dashboard:runningTasks"), value: loadingActivity ? "—" : running },
    { label: translate("dashboard:openIssues"), value: stats ? stats.total_issues - stats.resolved_issues : pendingStat },
    { label: translate("common:averageQualityScore"), value: stats?.avg_quality_score?.toFixed(1) ?? (loadingStats ? "—" : "0.0") },
    { label: translate("common:auditRules"), value: loadingRules ? "—" : `${ruleStats?.enabled ?? 0}/${ruleStats?.total ?? 0}` },
    { label: translate("common:promptTemplate"), value: loadingTemplates ? "—" : `${templateStats?.active ?? 0}/${templateStats?.total ?? 0}` },
  ];
  const largest = Math.max(...issueTypeData.map(entry => entry.value), 1);

  return (
    <div className="space-y-4 p-3 md:p-4">
      <div aria-busy={loadingStats}><Facts items={facts} /></div>

      <Panel title={translate("dashboard:riskByProject")} note={translate("dashboard:riskNote")} tools={<>
        <Button asChild variant="ghost"><Link to="/instant-analysis">{translate("dashboard:instantCodeAnalysis")}</Link></Button>
        <Button asChild variant="outline"><Link to="/projects">{translate("dashboard:createProject")}</Link></Button>
        <Button asChild><Link to="/agent-audit">{translate("agent:newAudit")}</Link></Button>
      </>}>
        {!risks.length ? <EmptyRow title={translate(loadingActivity ? "common:uiLoading" : "dashboard:noRiskYet")} />
        : <div className="overflow-x-auto"><table className="cyber-table">
          <thead><tr>
            <th scope="col">{translate("common:project")}</th><SeverityHeads />
            <th scope="col" className="w-1/4 max-md:hidden">{translate("common:securityScore")}</th>
            <th scope="col" className="!text-right max-sm:hidden">{translate("dashboard:lastAudit")}</th>
          </tr></thead>
          <tbody>{risks.map(task => {
            const score = Math.round(task.security_score ?? 0);
            const name = projectNames.get(task.project_id) ?? task.name ?? translate("common:unknownProject");
            return <tr key={task.id}>
              <td className="max-w-72 max-sm:max-w-36"><Link to={`/projects/${task.project_id}`} className="row-link" title={name}>{name}</Link></td>
              <SeverityCells counts={task} />
              <td className="max-md:hidden"><div className="flex items-center gap-3">
                <span aria-hidden="true" className="h-1.5 flex-1 bg-muted"><span className="block h-full bg-foreground/60" style={{ width: `${score}%` }} /></span>
                <span className="w-7 text-right font-semibold tabular-nums">{score}</span>
              </div></td>
              <td className="whitespace-nowrap text-right max-sm:hidden"><Link to={`/agent-audit/${task.id}`} className="tabular-nums underline-offset-2 hover:underline">{new Date(task.completed_at ?? task.created_at).toLocaleDateString(uiLocale())}</Link></td>
            </tr>;
          })}</tbody>
        </table></div>}
      </Panel>

      <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_24rem]">
        <Panel title={translate("dashboard:recentTasks")} tools={<Link to="/audit-tasks" className="text-sm font-semibold underline-offset-2 hover:underline">{translate("dashboard:viewAll")}</Link>}>
          <AuditTable tasks={recentTasks.slice(0, 7)} loading={loadingActivity} />
        </Panel>
        <div className="grid gap-4 md:max-xl:grid-cols-2">
          <Panel title={translate("dashboard:codeQualityTrend")}>
            {qualityTrendData.length > 0 ? <div className="py-2 pr-3"><ResponsiveContainer width="100%" height={180}>
              <LineChart margin={{ top: 12, right: 12, left: -12, bottom: 0 }} data={qualityTrendData}>
                <CartesianGrid vertical={false} stroke="var(--cyber-border)" />
                <XAxis dataKey="axisLabel" padding={{ left: 10, right: 18 }} stroke="var(--cyber-text-muted)" fontSize={12} tickLine={false} />
                <YAxis stroke="var(--cyber-text-muted)" fontSize={12} domain={[0, 100]} ticks={[0, 50, 100]} tickLine={false} axisLine={false} />
                <Tooltip content={<QualityTrendTooltip />} />
                <Line type="linear" dataKey="score" stroke="hsl(var(--foreground))" strokeWidth={2} isAnimationActive={false}
                  dot={{ fill: "hsl(var(--foreground))", stroke: "var(--cyber-bg)", strokeWidth: 2, r: 4 }} activeDot={{ r: 6, fill: "hsl(var(--primary))" }} />
              </LineChart>
            </ResponsiveContainer></div> : <EmptyRow title={translate(loadingActivity ? "common:uiLoading" : "dashboard:noQualityTrendDataYet")} />}
          </Panel>
          <Panel title={translate("dashboard:issuesByType")}>
            {issueTypeData.length > 0 ? <ul aria-label={translate("dashboard:issuesByType")} className="space-y-2.5 px-4 py-3 text-sm">
              {issueTypeData.map(({ type, name, value, percentage }) => <li key={type}>
                <div className="flex justify-between gap-3"><span className="min-w-0 break-words">{name}</span><span className="shrink-0 tabular-nums">{value.toLocaleString(uiLocale())} ({percentage}%)</span></div>
                <span aria-hidden="true" className="mt-1 block h-1.5 bg-muted"><span className={`block h-full ${type === "security" ? "bg-[#c8401f]" : "bg-foreground/45"}`} style={{ width: `${100 * value / largest}%` }} /></span>
              </li>)}
            </ul> : <EmptyRow title={translate(loadingDistribution ? "common:uiLoading" : "dashboard:noIssueDistributionDataYet")} />}
          </Panel>
        </div>
      </div>
    </div>
  );
}
