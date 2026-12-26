import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { getAgentTasks } from "@/shared/api/agentTasks";
import { useAsync } from "@/shared/hooks/useAsync";
import AuditTable from "@/components/audit/AuditTable";
import { phases } from "../workbench";

export function SplashScreen({ onComplete }: { onComplete: () => void }) {
  const { t: translate } = useTranslation();
  const { data: tasks, loading } = useAsync(() => getAgentTasks({ limit: 10 }).catch(() => []));

  return <div className="space-y-4 p-3 md:p-4">
    <section className="border border-border bg-card">
      <div className="flex flex-wrap items-center gap-x-8 gap-y-4 p-4 md:p-5">
        <p className="min-w-0 max-w-[68ch] flex-[1_1_20rem] text-base">{translate("agent:startIntro")}</p>
        <div className="flex flex-wrap gap-2">
          <Button onClick={onComplete}>{translate("agent:newAudit")}</Button>
          <Button asChild variant="outline"><Link to="/audit-tasks">{translate("common:auditTasks")}</Link></Button>
        </div>
      </div>
      <ol aria-label={translate("agent:auditSteps")} className="grid border-t border-border sm:grid-cols-3 xl:grid-cols-6">
        {phases.map(([key, label], index) => <li key={key} className="flex items-center gap-2.5 border-b border-border px-4 py-2.5 text-sm sm:border-r xl:border-b-0 xl:last:border-r-0">
          <span aria-hidden="true" className="grid size-6 shrink-0 place-items-center bg-muted font-semibold tabular-nums text-muted-foreground">{index + 1}</span>
          {translate(label)}
        </li>)}
      </ol>
    </section>
    <section className="border border-border bg-card">
      <h2 className="border-b border-border px-4 py-2.5 text-base">{translate("agent:recentAgentAudits")}</h2>
      <AuditTable loading={loading} tasks={(Array.isArray(tasks) ? tasks : []).map(task => ({ kind: "agent" as const, task }))} />
    </section>
  </div>;
}

export default SplashScreen;
