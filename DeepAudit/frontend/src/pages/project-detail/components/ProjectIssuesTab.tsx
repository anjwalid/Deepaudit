import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { IssueStatusMenu, issueStatusLabel } from "@/components/audit/IssueStatusMenu";
import { SeverityLabel } from "@/components/audit/IssueItem";
import { EmptyRow, Panel } from "@/components/layout/Panel";
import { AUDIT_ISSUE_STATUSES } from "@/shared/constants";
import type { IssuesSummary, LatestProblem } from "@/shared/types";

const agentStatusOptions = ["fixed", "wont_fix", "false_positive", "new"] as const;

export function ProjectIssuesTab(props: {
  hasAnyTasks: boolean;
  issuesSummary: IssuesSummary;
  loading: boolean;
  latestProblems: LatestProblem[];
  formatDate: (dateString: string) => string;
  onStatusChange?: (problem: LatestProblem, newStatus: string) => void;
}) {
  const { t: translate } = useTranslation();
  const { hasAnyTasks, issuesSummary, loading, latestProblems, formatDate, onStatusChange } = props;

  const summary = hasAnyTasks ? [
    translate("projects:auditSummary", { audits: issuesSummary.completedAuditTasksCount, agents: issuesSummary.completedAgentTasksCount }),
    issuesSummary.isLimited && translate("projects:showingTheLatestOfEach", { maxTasks: issuesSummary.maxTasks }),
    translate("projects:findingTotal", { count: latestProblems.length }),
  ].filter(Boolean).join("") : undefined;

  return <Panel title={translate("projects:latestFindings")} note={summary}>
    {loading ? <p role="status" className="px-4 py-10 text-center text-sm text-muted-foreground">{translate("projects:loadingIssues")}</p>
    : !latestProblems.length ? <EmptyRow title={translate("common:noIssuesFound")} hint={translate("projects:noIssuesFoundInTheLatestAuditOrNo")} />
    : <ul className="divide-y divide-border">{latestProblems.map((issue, index) => <li key={index} className="flex flex-wrap items-start gap-x-4 gap-y-2 px-4 py-3">
      <SeverityLabel value={issue.severity} />
      <div className="min-w-0 flex-[1_1_18rem]">
        <h4 className="text-sm font-semibold">{issue.title}</h4>
        <p className="break-all text-xs text-muted-foreground">
          {issue.file_path || translate("projects:unknownFile")}{issue.line_number != null && `:${issue.line_number}${issue.line_end != null && issue.line_end !== issue.line_number ? `-${issue.line_end}` : ""}`}
        </p>
        {issue.description && <p className="mt-1 line-clamp-2 max-w-[80ch] text-sm">{issue.description}</p>}
      </div>
      <div className="flex items-center gap-3 text-sm">
        <Link to={issue.kind === "agent" ? `/agent-audit/${issue.task_id}` : `/tasks/${issue.task_id}`} className="underline underline-offset-2 hover:decoration-primary"
          title={issue.task_created_at ? formatDate(issue.task_created_at) : undefined}>{translate("projects:viewTask")}</Link>
        {onStatusChange ? <IssueStatusMenu status={issue.status} options={issue.kind === "audit" ? AUDIT_ISSUE_STATUSES : agentStatusOptions}
          onChange={status => onStatusChange(issue, status)} /> : <span className="text-muted-foreground">{issueStatusLabel(issue.status)}</span>}
      </div>
    </li>)}</ul>}
  </Panel>;
}
