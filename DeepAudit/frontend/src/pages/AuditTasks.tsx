import { useTranslation } from "react-i18next";
import { useState, useEffect, useRef } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import AuditTable from "@/components/audit/AuditTable";
import { EmptyRow, Facts, Panel } from "@/components/layout/Panel";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Terminal, Download } from "lucide-react";
import { api } from "@/shared/config/database";
import { apiClient } from "@/shared/api/serverClient";
import type { AuditTask } from "@/shared/types";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";
import CreateTaskDialog from "@/components/audit/CreateTaskDialog";
import TerminalProgressDialog, { getTerminalTaskType } from "@/components/audit/TerminalProgressDialog";
import ExportReportDialog from "@/components/reports/ExportReportDialog";
import { auditStatus, getAgentTasks, cancelAgentTask, getAgentFindings, type AgentTask, type AgentFinding } from "@/shared/api/agentTasks";
import ReportExportDialog from "@/pages/AgentAudit/components/LazyReportExportDialog";

// Zombie task detection config
const ZOMBIE_TIMEOUT = 180000; // 3 minutes without progress is potentially stuck

// 任务类型标签
type TaskTab = "regular" | "agent";

export default function AuditTasks() {
  const { t: translate } = useTranslation();
  const navigate = useNavigate();
  const [activeTab, setActiveTab] = useState<TaskTab>("agent"); // 默认显示Agent任务

  // 普通任务状态
  const [tasks, setTasks] = useState<AuditTask[]>([]);
  const [loading, setLoading] = useState(true);
  const [searchTerm, setSearchTerm] = useState("");
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [showCreateDialog, setShowCreateDialog] = useState(false);
  const [cancellingTaskId, setCancellingTaskId] = useState<string | null>(null);
  const [showTerminal, setShowTerminal] = useState(false);
  const [currentTaskId, setCurrentTaskId] = useState<string | null>(null);
  const currentTaskType = getTerminalTaskType(tasks.find(task => task.id === currentTaskId)) ?? "repository";

  // Agent任务状态
  const [agentTasks, setAgentTasks] = useState<AgentTask[]>([]);
  const [agentLoading, setAgentLoading] = useState(true);
  const [cancellingAgentTaskId, setCancellingAgentTaskId] = useState<string | null>(null);
  const [exportingTaskId, setExportingTaskId] = useState<string | null>(null);
  const [showExportDialog, setShowExportDialog] = useState(false);
  const [exportTask, setExportTask] = useState<AuditTask | null>(null);
  const [exportIssues, setExportIssues] = useState<any[]>([]);
  // Agent 任务导出对话框状态
  const [showAgentExportDialog, setShowAgentExportDialog] = useState(false);
  const [exportAgentTask, setExportAgentTask] = useState<AgentTask | null>(null);
  const [exportAgentFindings, setExportAgentFindings] = useState<AgentFinding[]>([]);

  // Zombie task detection: track progress and time for each task
  const taskProgressRef = useRef<Map<string, { progress: number; time: number }>>(new Map());

  useEffect(() => {
    loadTasks();
    loadAgentTasks();
  }, []);

  // 加载Agent任务（支持静默更新，不触发 loading 状态）
  const loadAgentTasks = async (silent = false) => {
    try {
      if (!silent) {
        setAgentLoading(true);
      }
      const data = await getAgentTasks();
      setAgentTasks(data);
    } catch (error) {
      console.error('Failed to load agent tasks:', error);
      if (!silent) {
        toast.error(translate("audit:couldNotLoadAgentTasks"));
      }
    } finally {
      if (!silent) {
        setAgentLoading(false);
      }
    }
  };

  // Silently update active tasks progress (no loading state trigger)
  useEffect(() => {
    const activeTasks = tasks.filter(
      task => task.status === 'running' || task.status === 'pending'
    );

    if (activeTasks.length === 0) {
      taskProgressRef.current.clear();
      return;
    }

    const intervalId = setInterval(async () => {
      try {
        const updatedData = await api.getAuditTasks();

        setTasks(prevTasks => {
          return prevTasks.map(prevTask => {
            const updated = updatedData.find(t => t.id === prevTask.id);
            if (!updated) return prevTask;

            // Zombie task detection
            if (updated.status === 'running') {
              const currentProgress = updated.scanned_files || 0;
              const lastRecord = taskProgressRef.current.get(updated.id);

              if (lastRecord) {
                if (currentProgress !== lastRecord.progress) {
                  taskProgressRef.current.set(updated.id, { progress: currentProgress, time: Date.now() });
                } else if (Date.now() - lastRecord.time > ZOMBIE_TIMEOUT) {
                  toast.warning(translate("audit:taskMayHaveStoppedResponding", { value1: updated.project?.name || translate("common:unknown") }), {
                    id: `zombie-${updated.id}`,
                    duration: 10000,
                    action: {
                      label: translate("audit:cancelTask"),
                      onClick: () => handleCancelTask(updated.id),
                    },
                  });
                  taskProgressRef.current.set(updated.id, { progress: currentProgress, time: Date.now() });
                }
              } else {
                taskProgressRef.current.set(updated.id, { progress: currentProgress, time: Date.now() });
              }
            } else {
              taskProgressRef.current.delete(updated.id);
            }

            if (
              updated.status !== prevTask.status ||
              updated.scanned_files !== prevTask.scanned_files ||
              updated.issues_count !== prevTask.issues_count
            ) {
              return updated;
            }
            return prevTask;
          });
        });
      } catch (error) {
        console.error('Could not refresh task list:', error);
        toast.error(translate("audit:couldNotGetTaskStatusCheckYourConnection"), {
          id: 'network-error',
          duration: 5000,
        });
      }
    }, 3000);

    return () => clearInterval(intervalId);
  }, [tasks.map(t => t.id + t.status).join(',')]);

  // 自动刷新Agent任务（静默更新，不显示 loading）
  useEffect(() => {
    const activeAgentTasks = agentTasks.filter(
      task => task.status === 'running' || task.status === 'pending'
    );

    if (activeAgentTasks.length === 0) return;

    const intervalId = setInterval(() => loadAgentTasks(true), 5000);
    return () => clearInterval(intervalId);
  }, [agentTasks.map(t => t.id + t.status).join(',')]);

  const handleCancelTask = async (taskId: string) => {
    if (cancellingTaskId) return;

    try {
      setCancellingTaskId(taskId);
      await api.cancelAuditTask(taskId);
      toast.success(translate("common:taskCancelled"));
      await loadTasks();
    } catch (error: any) {
      console.error('Could not cancel task:', error);
      toast.error(error?.response?.data?.detail || translate("audit:couldNotCancelTask"));
    } finally {
      setCancellingTaskId(null);
    }
  };

  const handleCancelAgentTask = async (taskId: string) => {
    if (cancellingAgentTaskId) return;

    try {
      setCancellingAgentTaskId(taskId);
      await cancelAgentTask(taskId);
      toast.success(translate("audit:agentTaskCancelled"));
      // 取消后刷新列表，不使用静默模式以显示最新状态
      await loadAgentTasks(false);
    } catch (error: any) {
      console.error('Could not cancel agent task:', error);
      toast.error(error?.response?.data?.detail || translate("audit:couldNotCancelAgentTask"));
    } finally {
      setCancellingAgentTaskId(null);
    }
  };

  // 打开快速扫描任务导出对话框
  const handleOpenExportDialog = async (task: AuditTask) => {
    try {
      setExportingTaskId(task.id);
      // 获取任务的问题列表
      const issuesResponse = await apiClient.get(`/tasks/${task.id}/issues`);
      setExportTask(task);
      setExportIssues(issuesResponse.data || []);
      setShowExportDialog(true);
    } catch (error: any) {
      console.error('Could not load issues:', error);
      toast.error(translate("audit:couldNotLoadIssues"));
    } finally {
      setExportingTaskId(null);
    }
  };

  // 打开 Agent 任务导出对话框
  const handleOpenAgentExportDialog = async (task: AgentTask) => {
    try {
      setExportingTaskId(task.id);
      // 获取任务的 findings 列表
      const findings = await getAgentFindings(task.id);
      setExportAgentTask(task);
      setExportAgentFindings(findings);
      setShowAgentExportDialog(true);
    } catch (error: any) {
      console.error('Could not load findings:', error);
      toast.error(translate("audit:couldNotLoadAuditResults"));
    } finally {
      setExportingTaskId(null);
    }
  };

  const loadTasks = async () => {
    try {
      setLoading(true);
      const data = await api.getAuditTasks();
      setTasks(data);
    } catch (error) {
      console.error('Failed to load tasks:', error);
      toast.error(translate("audit:couldNotLoadTask"));
    } finally {
      setLoading(false);
    }
  };

  const handleFastScanStarted = (taskId: string) => {
    setCurrentTaskId(taskId);
    setShowTerminal(true);
  };

  const filteredTasks = tasks.filter(task => {
    const matchesSearch = task.project?.name.toLowerCase().includes(searchTerm.toLowerCase()) ||
      task.task_type.toLowerCase().includes(searchTerm.toLowerCase());
    const matchesStatus = statusFilter === "all" || task.status === statusFilter;
    return matchesSearch && matchesStatus;
  });

  const filteredAgentTasks = agentTasks.filter(task => {
    const matchesSearch = (task.name || '').toLowerCase().includes(searchTerm.toLowerCase()) ||
      task.task_type.toLowerCase().includes(searchTerm.toLowerCase());
    const matchesStatus = statusFilter === "all" || auditStatus(task) === statusFilter;
    return matchesSearch && matchesStatus;
  });

  // 统计数据
  const regularStats = {
    total: tasks.length,
    completed: tasks.filter(t => t.status === 'completed').length,
    running: tasks.filter(t => t.status === 'running').length,
    failed: tasks.filter(t => t.status === 'failed').length,
  };

  const agentStats = {
    total: agentTasks.length,
    completed: agentTasks.filter(t => auditStatus(t) === 'completed').length,
    incomplete: agentTasks.filter(t => auditStatus(t) === 'incomplete').length,
    running: agentTasks.filter(t => t.status === 'running').length,
    failed: agentTasks.filter(t => t.status === 'failed').length,
  };

  const filtering = Boolean(searchTerm) || statusFilter !== "all";
  const currentStats = activeTab === "agent" ? agentStats : regularStats;

  if ((activeTab === "regular" && loading) || (activeTab === "agent" && agentLoading)) {
    return (
      <div className="flex items-center justify-center min-h-[60vh]">
        <div className="text-center space-y-4">
          <div className="loading-spinner mx-auto" />
          <p className="text-muted-foreground text-sm">{translate("audit:loadingTaskData")}</p>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-4 p-3 md:p-4">

      <Tabs value={activeTab} onValueChange={value => setActiveTab(value as TaskTab)}>
        <TabsList className="w-full justify-start">
          {([["agent", "common:agentAuditHeading", agentStats], ["regular", "audit:quickScanTasks", regularStats]] as const).map(([key, label, stats]) =>
            <TabsTrigger key={key} value={key}>{translate(label)}<span className="bg-muted px-1.5 text-xs tabular-nums text-muted-foreground">{stats.total}</span></TabsTrigger>)}
        </TabsList>
      </Tabs>

      <Panel tools={<>
        <Facts className="mr-auto" items={[
          { label: translate("common:completed"), value: currentStats.completed },
          { label: translate("common:running"), value: currentStats.running },
          { label: translate("common:failed"), value: currentStats.failed },
          ...(activeTab === "agent" && agentStats.incomplete > 0 ? [{ label: translate("common:incomplete"), value: agentStats.incomplete }] : []),
        ]} />
        <Input type="search" className="w-full sm:w-64" value={searchTerm} onChange={(e) => setSearchTerm(e.target.value)}
          aria-label={translate(activeTab === "agent" ? "audit:searchAgentTasksByName" : "audit:searchByProjectOrTaskType")}
          placeholder={translate(activeTab === "agent" ? "audit:searchAgentTasksByName" : "audit:searchByProjectOrTaskType")} />
        <Select value={statusFilter} onValueChange={setStatusFilter}>
          <SelectTrigger aria-label={translate("common:status")} className="w-36"><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem value="all">{translate("auth:allStatuses")}</SelectItem>
            {(["running", "completed", "incomplete", "failed"] as const).map(value => <SelectItem key={value} value={value}>{translate(`common:${value}`)}</SelectItem>)}
          </SelectContent>
        </Select>
        <Button onClick={() => activeTab === "agent" ? navigate("/") : setShowCreateDialog(true)}>
          {translate(activeTab === "agent" ? "audit:newAgentAudit" : "common:newTask")}
        </Button>
      </>}>
        <AuditTable detailed loading={false}
          tasks={activeTab === "agent" ? filteredAgentTasks.map(task => ({ kind: "agent" as const, task })) : filteredTasks.map(task => ({ kind: "audit" as const, task }))}
          empty={<EmptyRow
            title={translate(filtering ? activeTab === "agent" ? "audit:noMatchingAgentTasks" : "audit:noMatchingTasks" : activeTab === "agent" ? "audit:noAgentAuditsYet" : "common:noAuditTasksYet")}
            hint={translate(filtering ? "audit:tryChangingYourSearchOrFilters" : activeTab === "agent" ? "audit:createYourFirstAgentAuditToBeginASecurity" : "common:createATaskToStartAnalyzingCodeQuality")} />}
          actions={({ kind, task }) => {
            const agent = kind === "agent";
            const active = task.status === "running" || task.status === "pending";
            const found = agent ? (task as AgentTask).findings_count : (task as AuditTask).issues_count;
            const cancelling = (agent ? cancellingAgentTaskId : cancellingTaskId) === task.id;
            return <>
              {active && <Button size="sm" variant="outline" disabled={cancelling} onClick={() => agent ? handleCancelAgentTask(task.id) : handleCancelTask(task.id)}>
                {translate(cancelling ? "audit:cancelling" : "common:cancel")}
              </Button>}
              {(task.status === "completed" || found > 0) && <Button size="icon" variant="ghost" className="size-8" disabled={exportingTaskId === task.id}
                aria-label={translate("common:exportReport")} title={translate("common:exportReport")}
                onClick={() => agent ? handleOpenAgentExportDialog(task as AgentTask) : handleOpenExportDialog(task as AuditTask)}><Download /></Button>}
            </>;
          }} />
      </Panel>

      {/* Create Task Dialog */}
      <CreateTaskDialog
        open={showCreateDialog}
        onOpenChange={setShowCreateDialog}
        onTaskCreated={loadTasks}
        onFastScanStarted={handleFastScanStarted}
      />

      {/* Terminal Progress Dialog for Fast Scan */}
      <TerminalProgressDialog
        open={showTerminal}
        onOpenChange={setShowTerminal}
        taskId={currentTaskId}
        taskType={currentTaskType}
      />

      {/* 快速扫描任务导出对话框 */}
      {exportTask && (
        <ExportReportDialog
          open={showExportDialog}
          onOpenChange={setShowExportDialog}
          task={exportTask}
          issues={exportIssues}
        />
      )}

      {/* Agent 任务导出对话框 */}
      {exportAgentTask && (
        <ReportExportDialog
          open={showAgentExportDialog}
          onOpenChange={setShowAgentExportDialog}
          task={exportAgentTask}
          findings={exportAgentFindings}
        />
      )}
    </div>
  );
}
