import type { ReactNode } from "react";
import { uiLocale } from "@/i18n";
import { useTranslation } from "react-i18next";
import { useAsync } from "@/shared/hooks/useAsync";
import { Button } from "@/components/ui/button";
import AuditTable, { runningStatuses } from "@/components/audit/AuditTable";
import {
  LineChart, Line, PieChart, Pie, Cell,
  XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer
} from "recharts";
import { api } from "@/shared/config/database";
import type { UnifiedTask } from "@/shared/types";
import { Link } from "react-router-dom";
import { getRuleSets } from "@/shared/api/rules";
import { getPromptTemplates } from "@/shared/api/prompts";
import { getAgentTasks } from "@/shared/api/agentTasks";

const issueTypes: Record<string, { name: string; color: string }> = {
  security: { name: "dashboard:securityIssues", color: "#9c212d" },
  bug: { name: "dashboard:potentialBugs", color: "#e85838" },
  performance: { name: "dashboard:performanceIssues", color: "#f8b818" },
  style: { name: "common:codeStyle", color: "#437ba3" },
  maintainability: { name: "common:maintainability", color: "#7f8c97" },
};

const tooltipClassName = "bg-popover text-popover-foreground border border-border rounded-md px-3 py-2 shadow-md text-xs";

interface IssueSlice {
  name: string;
  value: number;
  color: string;
  percentage: number;
}

interface ChartTooltipProps<T> {
  active?: boolean;
  payload?: ReadonlyArray<{ payload?: T }>;
}

function IssueDistributionEntry({ name, value, color, percentage }: IssueSlice) {
  return (
    <>
      <span aria-hidden="true" className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ backgroundColor: color }} />
      <span className="min-w-0 flex-1 break-words">{name}</span>
      <span className="shrink-0 tabular-nums">{value.toLocaleString(uiLocale())} ({percentage}%)</span>
    </>
  );
}

function IssueDistributionTooltip({ active, payload }: ChartTooltipProps<IssueSlice>) {
  const slice = payload?.[0]?.payload;
  if (!active || !slice) return null;
  return (
    <div role="tooltip" className={`${tooltipClassName} flex items-center gap-2`}>
      <IssueDistributionEntry {...slice} />
    </div>
  );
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
    getAgentTasks({ limit: 10 }).catch(() => []),
  ]);
  const unified: UnifiedTask[] = [
    ...(Array.isArray(tasks) ? tasks : []).map(task => ({ kind: "audit" as const, task })),
    ...(Array.isArray(agents) ? agents : []).map(task => ({ kind: "agent" as const, task })),
  ];
  const qualityTrendData = unified.flatMap(({ task }) =>
    task.completed_at && task.quality_score > 0 ? [{ date: task.completed_at, score: task.quality_score }] : []
  ).sort((a, b) => Date.parse(a.date) - Date.parse(b.date)).slice(-6);
  const recentTasks = unified.sort((a, b) => Date.parse(b.task.created_at) - Date.parse(a.task.created_at)).slice(0, 10);
  return { recentTasks, qualityTrendData };
}

function Widget({ title, action, children }: { title: string; action?: ReactNode; children: ReactNode }) {
  return <section className="min-w-0 border border-border bg-card">
    <header className="flex items-center justify-between gap-3 border-b border-border px-4 py-2">
      <h2 className="text-base">{title}</h2>{action}
    </header>
    {children}
  </section>;
}

export default function Dashboard() {
  const { t: translate } = useTranslation();
  const { data: stats, loading: loadingStats } = useAsync(api.getProjectStats);
  const { data: projects, loading: loadingProjects } = useAsync(api.getProjects);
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
  const recentProjects = Array.isArray(projects) ? projects.slice(0, 6) : [];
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
    color: issueTypes[type]?.color ?? "#6b7280",
    value,
    percentage: Math.round(value * 100 / totalIssues),
  }));
  const pendingStat = loadingStats ? "—" : 0;

  const running = recentTasks.filter(({ task }) => runningStatuses.includes(task.status)).length;
  const summary = [
    { label: "dashboard:totalProjects", value: stats?.total_projects ?? pendingStat, note: <>{translate("common:active")} {stats?.active_projects ?? pendingStat}</> },
    { label: "common:auditTasks", value: stats?.total_tasks ?? pendingStat, note: <>{translate("dashboard:completed")} {stats?.completed_tasks ?? pendingStat}</> },
    { label: "common:issuesFound", value: stats?.total_issues ?? pendingStat, note: <>{translate("dashboard:resolved")} {stats?.resolved_issues ?? pendingStat}</> },
    { label: "common:averageQualityScore", value: stats?.avg_quality_score?.toFixed(1) ?? (loadingStats ? "—" : "0.0"),
      note: translate(loadingStats ? "common:uiLoading" : stats?.avg_quality_score ? "dashboard:continuousImprovement" : "dashboard:noDataYet") },
  ];
  const system = [
    { label: "dashboard:runningTasks", value: loadingActivity ? "—" : running },
    { label: "dashboard:openIssues", value: stats ? stats.total_issues - stats.resolved_issues : pendingStat },
    { label: "common:auditRules", value: loadingRules ? "—" : `${ruleStats?.enabled ?? 0}/${ruleStats?.total ?? 0}` },
    { label: "common:promptTemplate", value: loadingTemplates ? "—" : `${templateStats?.active ?? 0}/${templateStats?.total ?? 0}` },
    { label: "dashboard:databaseMode", value: translate("dashboard:backend") },
  ];
  const empty = (label: string) => <p className="grid h-[220px] place-items-center text-sm text-muted-foreground">{translate(label)}</p>;

  return (
    <div className="space-y-3 p-3 md:p-4">
      <div className="flex flex-wrap gap-2">
        <Button asChild><Link to="/agent-audit">{translate("common:agentAuditHeading")}</Link></Button>
        <Button asChild variant="outline"><Link to="/instant-analysis">{translate("dashboard:instantCodeAnalysis")}</Link></Button>
        <Button asChild variant="outline"><Link to="/projects">{translate("dashboard:createProject")}</Link></Button>
        <Button asChild variant="outline"><Link to="/audit-tasks">{translate("dashboard:startAuditTask")}</Link></Button>
      </div>

      <dl aria-busy={loadingStats} className="grid grid-cols-2 gap-px border border-border bg-border lg:grid-cols-4">
        {summary.map(({ label, value, note }) => <div key={label} className="bg-card px-4 py-3">
          <dt className="stat-label">{translate(label)}</dt>
          <dd className="stat-value">{value}</dd>
          <dd className="text-sm text-muted-foreground">{note}</dd>
        </div>)}
      </dl>

      <div className="grid gap-3 xl:grid-cols-[minmax(0,1fr)_19rem]">
        <Widget title={translate("dashboard:recentTasks")} action={<Link to="/audit-tasks" className="text-sm font-semibold text-primary hover:underline">{translate("dashboard:viewAll")}</Link>}>
          <AuditTable tasks={recentTasks} loading={loadingActivity} />
        </Widget>
        <Widget title={translate("dashboard:systemStatus")}>
          <dl className="divide-y divide-border">
            {system.map(({ label, value }) => <div key={label} className="flex items-baseline justify-between gap-3 px-4 py-2 text-sm">
              <dt className="text-muted-foreground">{translate(label)}</dt><dd className="font-semibold tabular-nums">{value}</dd>
            </div>)}
          </dl>
        </Widget>
      </div>

      <div className="grid gap-3 lg:grid-cols-2">
        <Widget title={translate("dashboard:issuesByType")}>
          {issueTypeData.length > 0 ? (
            <div className="flex min-h-[220px] flex-wrap items-center justify-center gap-4 p-4">
              <div className="min-w-0 flex-[1_1_10rem]">
                <ResponsiveContainer width="100%" height={164}>
                  <PieChart>
                    <Pie data={issueTypeData} dataKey="value" innerRadius={44} outerRadius={72}
                      paddingAngle={issueTypeData.length > 1 ? 2 : 0}
                      stroke={issueTypeData.length > 1 ? "var(--cyber-bg)" : "none"}
                      strokeWidth={issueTypeData.length > 1 ? 2 : 0} label={false} labelLine={false}>
                      {issueTypeData.map(entry => <Cell key={entry.type} fill={entry.color} />)}
                    </Pie>
                    <Tooltip content={<IssueDistributionTooltip />} />
                  </PieChart>
                </ResponsiveContainer>
              </div>
              <ul aria-label={translate("dashboard:issuesByType")} className="min-w-0 flex-[1_1_13rem] space-y-2 text-sm">
                {issueTypeData.map(entry => <li key={entry.type} className="flex items-center gap-2"><IssueDistributionEntry {...entry} /></li>)}
              </ul>
            </div>
          ) : empty(loadingDistribution ? "common:uiLoading" : "dashboard:noIssueDistributionDataYet")}
        </Widget>
        <Widget title={translate("dashboard:codeQualityTrend")}>
          {qualityTrendData.length > 0 ? (
            <ResponsiveContainer width="100%" height={220}>
              <LineChart margin={{ top: 16, right: 32, left: 0, bottom: 8 }} data={qualityTrendData}>
                <CartesianGrid vertical={false} stroke="var(--cyber-border)" />
                <XAxis dataKey="axisLabel" padding={{ left: 10, right: 18 }} stroke="var(--cyber-text-muted)" fontSize={13} tickLine={false} />
                <YAxis stroke="var(--cyber-text-muted)" fontSize={13} domain={[0, 100]} tickLine={false} axisLine={false} />
                <Tooltip content={<QualityTrendTooltip />} />
                <Line type="linear" dataKey="score" stroke="hsl(var(--primary))" strokeWidth={2} isAnimationActive={false}
                  dot={{ fill: "hsl(var(--primary))", stroke: "var(--cyber-bg)", strokeWidth: 2, r: 4 }} activeDot={{ r: 6, fill: "hsl(var(--primary))" }} />
              </LineChart>
            </ResponsiveContainer>
          ) : empty(loadingActivity ? "common:uiLoading" : "dashboard:noQualityTrendDataYet")}
        </Widget>
      </div>

      <Widget title={translate("common:projects")}>
        {recentProjects.length > 0 ? <div className="overflow-x-auto"><table className="cyber-table">
          <thead><tr>
            <th>{translate("common:project")}</th><th>Description</th><th>{translate("common:status")}</th><th className="!text-right">{translate("common:created")}</th>
          </tr></thead>
          <tbody>{recentProjects.map(project => <tr key={project.id}>
            <td className="min-w-40"><Link to={`/projects/${project.id}`} className="font-semibold text-primary hover:underline">{project.name}</Link></td>
            <td className="w-full max-w-0 min-w-48 truncate text-muted-foreground" title={project.description}>{project.description || translate("dashboard:noDescription")}</td>
            <td><span className={project.is_active ? "cyber-badge-success" : "cyber-badge-muted"}>{translate(project.is_active ? "common:activeStatus" : "common:pausedStatus")}</span></td>
            <td className="whitespace-nowrap text-right tabular-nums text-muted-foreground">{new Date(project.created_at).toLocaleDateString(uiLocale())}</td>
          </tr>)}</tbody>
        </table></div> : <div className="px-4 py-8 text-center text-sm">
          <p className="font-semibold">{translate(loadingProjects ? "common:uiLoading" : "common:noProjectsYet")}</p>
          {!loadingProjects && <p className="text-muted-foreground">{translate("dashboard:createYourFirstProjectToStartAuditing")}</p>}
        </div>}
      </Widget>
    </div>
  );
}
