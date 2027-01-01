import { useTranslation } from "react-i18next";
import { useCallback, useMemo, useRef, useState } from "react";
import { useParams } from "react-router-dom";
import { AlertTriangle, Fingerprint, ListFilter, ShieldCheck, Terminal, Workflow } from "lucide-react";
import { toast } from "sonner";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { cancelAgentTask, resumeAgentTask } from "@/shared/api/agentTasks";
import CreateAgentTaskDialog from "@/components/agent/CreateAgentTaskDialog";
import { AgentErrorBoundary } from "./components/AgentErrorBoundary";
import { SplashScreen } from "./components/SplashScreen";
import { QueueNotice } from "@/components/audit/QueueNotice";
import { serverReason } from "@/shared/api/serverClient";
import { Header } from "./components/Header";
import { StatsPanel } from "./components/StatsPanel";
import { AuditSummary } from "./components/AuditSummary";
import { FindingsPanel } from "./components/FindingsPanel";
import { AuditSidebar } from "./components/AuditSidebar";
import { TraceSection } from "./components/LiveTrace";
import { SurfacePanel } from "./components/SurfacePanel";
import { SignalsPanel } from "./components/SignalsPanel";
import { SchemaPanel } from "./components/SchemaPanel";
import { ResourceView } from "./components/WorkbenchUI";
import ReportExportDialog from "./components/LazyReportExportDialog";
import { cn } from "@/shared/utils/utils";
import { useAuth } from "@/shared/context/AuthContext";
import { useTaskPermissions } from "@/shared/utils/permissions";
import { useAgentAuditState } from "./hooks/useAgentAuditState";
import "./workbench.css";

function Workbench({ taskId, onNew }: { taskId: string; onNew: () => void }) {
  const { t: translate } = useTranslation();
  const audit = useAgentAuditState(taskId);
  const { user } = useAuth();
  const { canCancel, canScan, canTriage } = useTaskPermissions(audit.task.data, user);
  // À l'ouverture : le journal pendant l'audit, les résultats une fois fini. Ensuite, l'onglet ne bouge plus tout seul.
  const [chosenTab, setTab] = useState<string | null>(null);
  const openedOn = useRef<string | null>(null);
  if (!openedOn.current && audit.task.data) openedOn.current = audit.running ? "trace" : "findings";
  const tab = chosenTab ?? openedOn.current ?? "findings";
  const [sideTab, setSideTab] = useState("tree");
  const [signalId, setSignalId] = useState<string | null>(null);
  const [agent, setAgent] = useState("");
  const [focusId, setFocusId] = useState<string | null>(null);
  const [exportOpen, setExportOpen] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [resuming, setResuming] = useState(false);
  const selectAgent = useCallback((id: string) => {
    setAgent(id);
    setSideTab("tree");
    if (id) setTab("trace");
  }, []);
  const selectSideTab = (key: string) => { setAgent(""); setSideTab(key); };
  const selectSignal = (id: string) => { setSignalId(id); setTab("signals"); };
  const { data: findings, refresh: refreshFindings } = audit.findings;
  const findingsById = useMemo(() => {
    const byId = new Map(findings?.map(finding => [finding.id, finding]));
    for (const finding of findings ?? []) {
      if (finding.candidate_id) byId.set(finding.candidate_id, finding);
    }
    return byId;
  }, [findings]);
  const selectFinding = useCallback((id: string) => {
    const finding = findingsById.get(id);
    if (!finding) refreshFindings();
    setFocusId(finding?.id ?? id);
    setTab("findings");
  }, [findingsById, refreshFindings]);
  async function cancel() {
    if (!canCancel || !audit.v2 || cancelling) return;
    setCancelling(true);
    try {
      await cancelAgentTask(taskId);
      toast.success(translate("agent:stopRequested"));
      audit.task.refresh();
    } catch { toast.error(translate("agent:couldNotStopTask")); }
    finally { setCancelling(false); }
  }
  async function resume() {
    if (!canScan || !audit.v2 || audit.running || resuming) return;
    setResuming(true);
    try {
      await resumeAgentTask(taskId);
      toast.success(translate("agent:auditResumedFromTheLatestCheckpoint"));
      audit.task.refresh();
    } catch (error) { toast.error(serverReason(error) ?? translate("agent:couldNotResumeFromCheckpoint")); }
    finally { setResuming(false); }
  }
  const content = "custom-scrollbar min-h-0 min-w-0 overflow-y-auto p-4 lg:p-5";
  return <div className="audit-workbench flex min-h-[calc(100dvh-3rem)] min-w-0 flex-col bg-background text-foreground lg:h-[calc(100dvh-3rem)] lg:min-h-0 lg:overflow-hidden">
    <ResourceView resource={audit.task} label={translate("common:auditTasks")}>{task => {
      const canResume = canScan && audit.v2 && !audit.running && (
        ["failed", "cancelled", "paused"].includes(task.status) || Boolean(task.error_message) ||
        (audit.slices.data?.some(s => s.status === "failed") ?? false) ||
        (task.slices_total > 0 && task.slices_completed === 0)
      );
      const panels = [
        { key: "findings", label: translate("agent:findingsAndEvidenceChains"), icon: ShieldCheck, count: audit.findings.data?.filter(f => !audit.v2 || f.critic_verdict !== "rejected_fp").length ?? task.findings_count },
        { key: "trace", label: translate("agent:liveTrace"), icon: Terminal },
        ...(audit.v2 ? [{ key: "schema", label: translate("agent:schema"), icon: Workflow },
          { key: "surface", label: translate("agent:attackSurfaceAndSharedBlackboard"), icon: Fingerprint },
          { key: "signals", label: translate("agent:sastSignalPool"), icon: ListFilter, count: audit.signals.data?.length ?? task.signals_total }] : []),
      ];
      return <>
        <Header task={task} isRunning={audit.running} canCancel={canCancel} isCancelling={cancelling} onCancel={cancel}
          canResume={canResume} isResuming={resuming} onResume={resume} onExport={() => setExportOpen(true)} onNewAudit={onNew} />
        <QueueNotice place={task.queue} />
        {task.error_message && <div role="alert" className="flex shrink-0 items-center gap-2 border-b border-destructive/30 bg-destructive/5 px-4 py-1.5 text-xs text-destructive">
          <AlertTriangle className="size-3.5 shrink-0" /><span className="max-h-20 overflow-auto break-words">{task.error_message}</span>
        </div>}
        <div className="flex min-h-0 min-w-0 flex-1 flex-col lg:flex-row lg:overflow-hidden">
          <Tabs value={tab} onValueChange={key => { setTab(key); setFocusId(null); setSignalId(null); }}
            className="audit-main min-h-0 min-w-0 flex-1 gap-0 border-border lg:overflow-hidden lg:border-r">
            <TraceSection active={tab === "trace"} trace={audit.trace} tree={audit.treeNodes} findingsById={findingsById}
              task={task} running={audit.running} agent={agent} onAgent={selectAgent} onFinding={selectFinding}>
              <div className="audit-tab-strip custom-scrollbar min-w-0 overflow-x-auto ">
                <TabsList aria-label={translate("agent:auditWorkbench")} className="h-10 min-w-max border-0">
                  {panels.map(({ key, label, icon: Icon, count }) => <TabsTrigger key={key} value={key} aria-label={label}
                    className="min-h-10 gap-1.5 whitespace-normal px-2.5 text-left text-sm">
                    <Icon className="audit-tab-icon size-3.5" />{label}
                    {count != null && <span className="bg-muted px-1.5 text-xs text-muted-foreground">{count}</span>}
                  </TabsTrigger>)}
                </TabsList>
              </div>
            </TraceSection>
            <TabsContent value="findings" className={content}>
              <AuditSummary task={task} running={audit.running} />
              <ResourceView resource={audit.findings} label={translate("agent:vulnerabilityFindings")}>{findings => <FindingsPanel key={focusId} findings={findings} legacy={!audit.v2} canTriage={canTriage} focusId={focusId} refresh={audit.findings.refresh} />}</ResourceView>
            </TabsContent>
            {audit.v2 && <>
              <TabsContent value="schema" className={content}>
                <SchemaPanel audit={audit} task={task} onAgent={selectAgent} onFinding={selectFinding} onBoard={() => setTab("surface")} />
              </TabsContent>
              <TabsContent value="surface" className={content}>
                <ResourceView resource={audit.blackboard} label={translate("agent:sharedBlackboard")}>{notes => <SurfacePanel task={task} notes={notes} signals={audit.signals.data} onSignal={selectSignal} />}</ResourceView>
              </TabsContent>
              <TabsContent value="signals" className={content}>
                <ResourceView resource={audit.signals} label={translate("agent:sastSignals")}>{signals => <SignalsPanel key={signalId} signals={signals} focusId={signalId} onFinding={selectFinding} />}</ResourceView>
              </TabsContent>
            </>}
          </Tabs>
          <aside aria-label={translate("agent:auditNavigation")} className={cn("flex min-h-0 w-full shrink-0 flex-col border-t border-border bg-background lg:w-[320px] lg:border-t-0 xl:w-[360px]", (tab === "schema" || tab === "findings") && "hidden lg:hidden")}>
            <AuditSidebar audit={audit} agent={agent} onAgent={selectAgent} tab={sideTab} onTab={selectSideTab} />
            <StatsPanel task={task} findings={audit.findings.data} onFindings={() => { setFocusId(null); setTab("findings"); }} />
          </aside>
        </div>
        {exportOpen && <ReportExportDialog open={exportOpen} onOpenChange={setExportOpen} task={task} findings={audit.findings.data ?? []} />}
      </>;
    }}</ResourceView>
  </div>;
}

export default function AgentAuditPage() {
  const { taskId } = useParams<{ taskId: string }>();
  const [creating, setCreating] = useState(false);
  const openCreate = () => setCreating(true);
  return <AgentErrorBoundary key={taskId} taskId={taskId} onRetry={() => window.location.reload()}>
    {taskId ? <Workbench taskId={taskId} onNew={openCreate} /> : <SplashScreen onComplete={openCreate} />}
    {creating && <CreateAgentTaskDialog open={creating} onOpenChange={setCreating} />}
  </AgentErrorBoundary>;
}
