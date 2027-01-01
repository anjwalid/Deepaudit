import { QueueNotice } from "@/components/audit/QueueNotice";
import { uiLocale } from "@/i18n";
import { IssueItem } from "@/components/audit/IssueItem";
import { EmptyRow, Facts, Panel } from "@/components/layout/Panel";
import { useTranslation } from "react-i18next";
import { useState, useEffect, useMemo } from "react";
import { useParams, Link } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/progress";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { IssueStatusMenu, issueStatusLabel } from "@/components/audit/IssueStatusMenu";
import { ArrowLeft, Activity, AlertTriangle, CheckCircle, Clock, XCircle } from "lucide-react";
import { AUDIT_ISSUE_STATUSES, ISSUE_TYPES } from "@/shared/constants";
import { useAuth } from "@/shared/context/AuthContext";
import { useTaskPermissions } from "@/shared/utils/permissions";
import { api } from "@/shared/config/database";
import type { AuditTask, AuditIssue } from "@/shared/types";
import { toast } from "sonner";
import ExportReportDialog from "@/components/reports/ExportReportDialog";
import { calculateTaskProgress } from "@/shared/utils/utils";
import { isRepositoryProject, getSourceTypeLabel, getRepositoryPlatformLabel } from "@/shared/utils/projectUtils";
import { parseAiExplain } from "@/shared/utils/parseAiExplain";

const issueTypeLabels = {
  [ISSUE_TYPES.SECURITY]: "audit:security",
  [ISSUE_TYPES.BUG]: "dashboard:potentialBugs",
  [ISSUE_TYPES.PERFORMANCE]: "common:performance",
  [ISSUE_TYPES.STYLE]: "common:codeStyle",
  [ISSUE_TYPES.MAINTAINABILITY]: "common:maintainability",
};

const severityTabs = [
  {
    severity: "critical",
    emptyTitle: "audit:noCriticalIssuesFound", emptyDetail: "audit:theCodePassedCriticalSeverityChecks",
  },
  {
    severity: "high",
    emptyTitle: "audit:noHighPriorityIssuesFound", emptyDetail: "audit:theCodePassedHighPriorityChecks",
  },
  {
    severity: "medium",
    emptyTitle: "audit:noMediumPriorityIssuesFound", emptyDetail: "audit:theCodePassedMediumPriorityChecks",
  },
  {
    severity: "low",
    emptyTitle: "audit:noLowPriorityIssuesFound", emptyDetail: "audit:theCodePassedLowPriorityChecks",
  },
] as const;

function IssuesList({ issues, onStatusChange }: {
  issues: AuditIssue[];
  onStatusChange?: (issue: AuditIssue, newStatus: AuditIssue["status"]) => void;
}) {
  const { t: translate } = useTranslation();
  const [search, setSearch] = useState("");
  const [issueType, setIssueType] = useState("all");
  const [status, setStatus] = useState("all");
  const [severity, setSeverity] = useState("all");
  const keyword = search.trim().toLowerCase();
  const matchingIssues = useMemo(() => issues.filter(issue =>
    (issueType === "all" || issue.issue_type === issueType) &&
    (status === "all" || issue.status === status) &&
    (!keyword || [issue.title, issue.file_path, issue.description, issue.code_snippet, issue.message]
      .some(field => field?.toLowerCase().includes(keyword)))
  ), [issues, issueType, status, keyword]);
  const tabs = useMemo(() => severityTabs.map(tab => ({
    ...tab, issues: matchingIssues.filter(issue => issue.severity === tab.severity),
  })), [matchingIssues]);
  const listFilterCount = [Boolean(keyword), issueType !== "all", status !== "all"].filter(Boolean).length;
  const activeFilterCount = listFilterCount + Number(severity !== "all");
  function clearFilters() {
    setSearch("");
    setIssueType("all");
    setStatus("all");
    setSeverity("all");
  }

  const renderIssue = (issue: AuditIssue, index: number) => <IssueItem key={issue.id || index}
    severity={issue.severity} title={issue.title || issue.message} description={issue.description} code={issue.code_snippet} suggestion={issue.suggestion}
    location={[issue.file_path, issue.line_number, issue.column_number].filter(Boolean).join(":")}
    type={translate(issueTypeLabels[issue.issue_type as keyof typeof issueTypeLabels] ?? issue.issue_type)}
    explanation={issue.ai_explanation ? parseAiExplain(issue.ai_explanation) : null}
    status={onStatusChange ? <IssueStatusMenu status={issue.status} options={AUDIT_ISSUE_STATUSES} onChange={value => onStatusChange(issue, value)} />
      : <span className="text-sm text-muted-foreground">{issueStatusLabel(issue.status)}</span>} />;

  if (issues.length === 0) return <EmptyRow title={translate("audit:noIssuesFound")} />;

  const activeTab = tabs.find(tab => tab.severity === severity);
  const visibleIssues = activeTab?.issues ?? matchingIssues;
  const emptyState = activeTab && listFilterCount === 0
    ? <EmptyRow title={translate(activeTab.emptyTitle)} hint={translate(activeTab.emptyDetail)} />
    : <EmptyRow title={translate("agent:noFindingsMatchTheseFilters")} />;
  return (
    <Tabs value={severity} onValueChange={setSeverity} className="w-full gap-0">
      <div className="flex flex-wrap items-center gap-2 px-4 py-3">
        <Input type="search" aria-label={translate("audit:searchIssues")} placeholder={translate("audit:searchIssues")}
          value={search} onChange={event => setSearch(event.target.value)} className="h-9 flex-[1_1_14rem] px-3 py-1 text-sm" />
        <Select value={issueType} onValueChange={setIssueType}>
          <SelectTrigger aria-label={translate("audit:issueType")} className="h-9 w-auto gap-2 px-3 py-1 text-sm"><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem value="all">{translate("audit:allTypes")}</SelectItem>
            {Object.entries(issueTypeLabels).map(([value, key]) => <SelectItem key={value} value={value}>{translate(key)}</SelectItem>)}
          </SelectContent>
        </Select>
        <Select value={status} onValueChange={setStatus}>
          <SelectTrigger aria-label={translate("audit:triageStatus")} className="h-9 w-auto gap-2 px-3 py-1 text-sm"><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem value="all">{translate("agent:allTriageStatuses")}</SelectItem>
            {AUDIT_ISSUE_STATUSES.map(value => <SelectItem key={value} value={value}>{issueStatusLabel(value)}</SelectItem>)}
          </SelectContent>
        </Select>
        {activeFilterCount > 0 && <>
          <span className="text-xs text-muted-foreground">{translate("audit:activeFilterCount", { count: activeFilterCount })}</span>
          <Button type="button" variant="ghost" size="sm" onClick={clearFilters}>{translate("agent:clearFilters")}</Button>
        </>}
      </div>
      <TabsList className="w-full justify-start px-2">
        <TabsTrigger value="all">
          {translate("audit:allIssuesTab")}{matchingIssues.length})
        </TabsTrigger>
        {tabs.map(tab => <TabsTrigger key={tab.severity} value={tab.severity}>
          {translate(`audit:${tab.severity}`)}{tab.issues.length})
        </TabsTrigger>)}
      </TabsList>

      {["all", ...tabs.map(tab => tab.severity)].map(value => (
        <TabsContent key={value} value={value} className="divide-y divide-border">
          {value === severity && (visibleIssues.length ? visibleIssues.map(renderIssue) : emptyState)}
        </TabsContent>
      ))}
    </Tabs>
  );
}

export default function TaskDetail() {
  const { t: translate } = useTranslation();
  const { id } = useParams<{ id: string }>();
  const [task, setTask] = useState<AuditTask | null>(null);
  const { user } = useAuth();
  const { canCancel, canTriage } = useTaskPermissions(task?.id === id ? task : null, user);
  const [issues, setIssues] = useState<AuditIssue[]>([]);
  const [loading, setLoading] = useState(true);
  const [exportDialogOpen, setExportDialogOpen] = useState(false);
  const [cancelling, setCancelling] = useState(false);

  // Zombie task detection
  const [lastProgressTime, setLastProgressTime] = useState<number>(Date.now());
  const [lastProgress, setLastProgress] = useState<number>(0);
  const ZOMBIE_TIMEOUT = 180000;

  useEffect(() => {
    if (id) {
      loadTaskDetail();
    }
  }, [id]);

  // Silent progress update for running tasks
  useEffect(() => {
    if (!task || !id) {
      return;
    }

    if (task.status === 'running' || task.status === 'pending') {
      const intervalId = setInterval(async () => {
        try {
          const [taskData, issuesData] = await Promise.all([
            api.getAuditTaskById(id),
            api.getAuditIssues(id)
          ]);

          if (!taskData) {
            console.error('Could not fetch task data');
            return;
          }

          const currentProgress = taskData.scanned_files || 0;
          if (currentProgress !== lastProgress) {
            setLastProgress(currentProgress);
            setLastProgressTime(Date.now());
          } else if (taskData.status === 'running' && Date.now() - lastProgressTime > ZOMBIE_TIMEOUT) {
            toast.warning(canCancel ? translate("audit:taskMayHaveStoppedRespondingCancelItAndTry") : translate("audit:taskMayHaveStoppedResponding", { value1: id }), {
              id: 'zombie-warning',
              duration: 10000,
            });
          }

          if (
            taskData.status !== task.status ||
            taskData.scanned_files !== task.scanned_files ||
            taskData.issues_count !== task.issues_count
          ) {
            setTask(taskData);
            setIssues(issuesData);

            if (['completed', 'failed', 'cancelled'].includes(taskData.status)) {
              clearInterval(intervalId);
            }
          }
        } catch (error) {
          console.error('Could not refresh task:', error);
          toast.error(translate("audit:couldNotGetTaskStatusCheckYourConnection"), {
            id: 'network-error',
            duration: 5000,
          });
        }
      }, 3000);

      return () => clearInterval(intervalId);
    }
  }, [task?.status, task?.scanned_files, id, lastProgress, lastProgressTime, canCancel]);

  const handleCancelTask = async () => {
    if (!id || !canCancel || cancelling) return;

    try {
      setCancelling(true);
      await api.cancelAuditTask(id);
      toast.success(translate("common:taskCancelled"));
      const taskData = await api.getAuditTaskById(id);
      if (taskData) {
        setTask(taskData);
      }
    } catch (error: any) {
      console.error('Could not cancel task:', error);
      toast.error(error?.response?.data?.detail || translate("audit:couldNotCancelTask"));
    } finally {
      setCancelling(false);
    }
  };

  const loadTaskDetail = async () => {
    if (!id) return;

    try {
      setLoading(true);
      const [taskData, issuesData] = await Promise.all([
        api.getAuditTaskById(id),
        api.getAuditIssues(id)
      ]);

      setTask(taskData);
      setIssues(issuesData);
    } catch (error) {
      console.error('Failed to load task detail:', error);
      toast.error(translate("audit:couldNotLoadTaskDetails"));
    } finally {
      setLoading(false);
    }
  };

  const handleIssueStatusChange = async (issue: AuditIssue, newStatus: AuditIssue["status"]) => {
    if (!id || !canTriage) return;
    try {
      await api.updateAuditIssue(id, issue.id, { status: newStatus });
      toast.success(translate("common:statusUpdated"));
      const issuesData = await api.getAuditIssues(id);
      setIssues(issuesData);
    } catch (error) {
      console.error("Failed to update issue status:", error);
      toast.error(translate("common:couldNotUpdateStatus"));
    }
  };

  const getStatusBadge = (status: string) => {
    switch (status) {
      case 'completed':
        return <Badge className="cyber-badge-success">{translate("common:complete")}</Badge>;
      case 'running':
        return <Badge className="cyber-badge-info">{translate("common:running")}</Badge>;
      case 'failed':
        return <Badge className="cyber-badge-danger">{translate("common:failed")}</Badge>;
      case 'cancelled':
        return <Badge className="cyber-badge-muted">{translate("common:cancelled")}</Badge>;
      default:
        return <Badge className="cyber-badge-muted">{translate("common:waiting")}</Badge>;
    }
  };

  const getStatusIcon = (status: string) => {
    switch (status) {
      case 'completed': return <CheckCircle className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />;
      case 'running': return <Activity className="w-4 h-4 text-sky-700 dark:text-sky-400" />;
      case 'failed': return <AlertTriangle className="w-4 h-4 text-rose-700 dark:text-rose-400" />;
      case 'cancelled': return <XCircle className="w-4 h-4 text-muted-foreground" />;
      default: return <Clock className="w-4 h-4 text-muted-foreground" />;
    }
  };

  const formatDate = (dateString: string) => {
    return new Date(dateString).toLocaleDateString(uiLocale(), {
      year: 'numeric',
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit'
    });
  };

  if (loading) {
    return (
      <div className="flex items-center justify-center min-h-[60vh]">
        <div className="text-center space-y-4">
          <div className="loading-spinner mx-auto" />
          <p className="text-muted-foreground text-sm">{translate("audit:loadingTaskDetails")}</p>
        </div>
      </div>
    );
  }

  if (!task) {
    return (
      <div className="space-y-4 p-3 md:p-4">
        <div className="flex items-center space-x-4">
          <Link to="/audit-tasks">
            <Button variant="outline" size="sm" className="cyber-btn-ghost h-10 w-10 p-0">
              <ArrowLeft className="w-5 h-5" />
            </Button>
          </Link>
        </div>
        <Panel><EmptyRow title={translate("audit:taskNotFound")} hint={translate("audit:checkTheTaskId")} /></Panel>
      </div>
    );
  }

  const exclusions: string[] = task.exclude_patterns ? JSON.parse(task.exclude_patterns) : [];
  const progressPercentage = calculateTaskProgress(task.scanned_files, task.total_files, task.status);

  return (
    <div className="space-y-4 p-3 md:p-4">

      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <Button asChild variant="ghost" size="icon"><Link to="/audit-tasks" aria-label={translate("agent:backToAuditTasks")} title={translate("agent:backToAuditTasks")}><ArrowLeft /></Link></Button>
        <h2 className="min-w-0 break-words text-xl">{task.project ? <Link to={`/projects/${task.project.id}`} className="underline-offset-4 hover:underline">{task.project.name}</Link>
          : translate("audit:projectDetailsUnavailable")}</h2>
        {getStatusBadge(task.status)}
        <div className="ml-auto flex gap-2">
          {canCancel && (task.status === "running" || task.status === "pending") && <Button variant="outline" onClick={handleCancelTask} disabled={cancelling}>
            {translate(cancelling ? "audit:cancelling" : "audit:cancelTask")}</Button>}
          {task.status === "completed" && <Button onClick={() => setExportDialogOpen(true)}>{translate("common:exportReport")}</Button>}
        </div>
      </div>
      <QueueNotice place={task.queue} />
      {task.status !== "completed" && !task.queue && <Progress aria-label={translate("audit:scanProgress")} value={progressPercentage} className="h-1.5 bg-muted [&>div]:bg-primary" />}

      <Panel tools={<Facts items={[
        { label: translate("common:issuesFound"), value: task.issues_count },
        { label: translate("common:qualityScore"), value: task.quality_score.toFixed(1) },
        { label: translate("common:files"), value: `${task.scanned_files || 0}/${task.total_files || 0}`, note: `${progressPercentage} %` },
        { label: translate("common:linesOfCode"), value: task.total_lines.toLocaleString(uiLocale()) },
      ]} />}>
        <dl className="grid gap-x-8 gap-y-2 px-4 py-3 text-sm sm:grid-cols-2 xl:grid-cols-4">
          {[
            { label: "audit:taskType", value: translate(task.task_type === "repository" ? "audit:repositoryAuditTask" : "common:instantAnalysisTask") },
            { label: "audit:targetBranch", value: task.branch_name || translate("common:defaultBranch") },
            task.model_name && { label: "aiModel:usedForAudit", value: task.model_name },
            { label: "common:created", value: formatDate(task.created_at) },
            task.completed_at && { label: "audit:completedAt", value: formatDate(task.completed_at) },
            task.project && { label: "common:projectType", value: getSourceTypeLabel(task.project.source_type) },
            task.project && isRepositoryProject(task.project) && { label: "common:repositoryPlatform", value: getRepositoryPlatformLabel(task.project.repository_type) },
            task.project?.programming_languages && { label: "common:programmingLanguage", value: (JSON.parse(task.project.programming_languages) as string[]).join(", ") },
            exclusions.length > 0 && { label: "audit:exclusionPatterns", value: exclusions.join(", ") },
          ].map(row => row && <div key={row.label} className="min-w-0"><dt className="text-xs text-muted-foreground">{translate(row.label)}</dt><dd className="break-words">{row.value}</dd></div>)}
        </dl>
        {task.scan_config && <details className="border-t border-border px-4 py-2.5 text-sm">
          <summary className="w-fit cursor-pointer text-muted-foreground hover:text-foreground">{translate("audit:scanSettings")}</summary>
          <pre className="mt-2 overflow-x-auto bg-muted px-3 py-2 text-xs leading-5">{JSON.stringify(JSON.parse(task.scan_config), null, 2)}</pre>
        </details>}
      </Panel>

      {/* Issues List */}
      {issues.length > 0 && <Panel title={`${translate("audit:issuesHeading")}${issues.length})`}>
        <IssuesList issues={issues} onStatusChange={canTriage ? handleIssueStatusChange : undefined} />
      </Panel>}

      {/* Export Report Dialog */}
      {task && (
        <ExportReportDialog
          open={exportDialogOpen}
          onOpenChange={setExportDialogOpen}
          task={task}
          issues={issues}
        />
      )}
    </div>
  );
}
