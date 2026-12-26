import { useTranslation } from "react-i18next";
import { Facts } from "@/components/layout/Panel";

export type ProjectCombinedStats = {
  totalTasks: number;
  completedTasks: number;
  totalIssues: number;
  avgQualityScore: number;
};

export function ProjectStatsCards({ stats }: { stats: ProjectCombinedStats }) {
  const { t } = useTranslation();
  return <Facts items={[
    { label: t("common:auditTasks"), value: stats.totalTasks },
    { label: t("common:completed"), value: stats.completedTasks },
    { label: t("common:issuesFound"), value: stats.totalIssues },
    { label: t("common:averageQualityScore"), value: stats.completedTasks ? stats.avgQualityScore.toFixed(1) : "—" },
  ]} />;
}
