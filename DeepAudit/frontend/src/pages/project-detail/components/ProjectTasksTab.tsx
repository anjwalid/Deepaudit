import { useTranslation } from "react-i18next";
import AuditTable from "@/components/audit/AuditTable";
import { EmptyRow, Panel } from "@/components/layout/Panel";
import { Button } from "@/components/ui/button";
import type { UnifiedTask } from "@/shared/types";

export function ProjectTasksTab({ unifiedTasks, canCreateTask, onCreateTask }: {
  unifiedTasks: UnifiedTask[]; canCreateTask: boolean; onCreateTask: () => void;
}) {
  const { t } = useTranslation();
  return <Panel title={t("projects:auditTasks")} tools={canCreateTask && <Button size="sm" onClick={onCreateTask}>{t("common:newTask")}</Button>}>
    <AuditTable detailed tasks={unifiedTasks} loading={false} empty={<EmptyRow title={t("common:noAuditTasksYet")}
      hint={canCreateTask && t("common:createATaskToStartAnalyzingCodeQuality")} />} />
  </Panel>;
}
