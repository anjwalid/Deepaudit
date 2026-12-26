import { uiLocale } from "@/i18n";
import { EmptyRow, Facts, Panel } from "@/components/layout/Panel";
import { useTranslation } from "react-i18next";
import { useState, useEffect } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from "@/components/ui/alert-dialog";
import { RotateCcw, AlertTriangle } from "lucide-react";
import { api } from "@/shared/config/database";
import type { Project } from "@/shared/types";
import { toast } from "sonner";
import { isRepositoryProject, getSourceTypeBadge } from "@/shared/utils/projectUtils";

export default function RecycleBin() {
  const { t: translate } = useTranslation();
  const [deletedProjects, setDeletedProjects] = useState<Project[]>([]);
  const [loading, setLoading] = useState(true);
  const [searchTerm, setSearchTerm] = useState("");
  const [showRestoreDialog, setShowRestoreDialog] = useState(false);
  const [showPermanentDeleteDialog, setShowPermanentDeleteDialog] = useState(false);
  const [selectedProject, setSelectedProject] = useState<Project | null>(null);

  useEffect(() => {
    loadDeletedProjects();
  }, []);

  const loadDeletedProjects = async () => {
    try {
      setLoading(true);
      const data = await api.getDeletedProjects();
      setDeletedProjects(data);
    } catch (error) {
      console.error('Failed to load deleted projects:', error);
      toast.error(translate("dashboard:couldNotLoadDeletedProjects"));
    } finally {
      setLoading(false);
    }
  };

  const handleRestoreClick = (project: Project) => {
    setSelectedProject(project);
    setShowRestoreDialog(true);
  };

  const handlePermanentDeleteClick = (project: Project) => {
    setSelectedProject(project);
    setShowPermanentDeleteDialog(true);
  };

  const handleConfirmRestore = async () => {
    if (!selectedProject) return;

    try {
      await api.restoreProject(selectedProject.id);
      toast.success(translate("dashboard:projectRestored", { name: selectedProject.name }));
      setShowRestoreDialog(false);
      setSelectedProject(null);
      loadDeletedProjects();
    } catch (error) {
      console.error('Failed to restore project:', error);
      toast.error(translate("dashboard:couldNotRestoreProject"));
    }
  };

  const handleConfirmPermanentDelete = async () => {
    if (!selectedProject) return;

    try {
      await api.permanentlyDeleteProject(selectedProject.id);

      toast.success(translate("dashboard:projectPermanentlyDeleted", { name: selectedProject.name }));
      setShowPermanentDeleteDialog(false);
      setSelectedProject(null);
      loadDeletedProjects();
    } catch (error) {
      console.error('Failed to permanently delete project:', error);
      toast.error(translate("dashboard:couldNotPermanentlyDeleteProject"));
    }
  };

  const filteredProjects = deletedProjects.filter(project =>
    project.name.toLowerCase().includes(searchTerm.toLowerCase()) ||
    project.description?.toLowerCase().includes(searchTerm.toLowerCase())
  );

  const formatDate = (dateString: string) => {
    return new Date(dateString).toLocaleDateString(uiLocale());
  };

  if (loading) {
    return (
      <div className="flex items-center justify-center min-h-screen cyber-bg-elevated">
        <div className="text-center space-y-4">
          <div className="loading-spinner mx-auto" />
          <p className="text-muted-foreground text-sm">{translate("common:loading")}</p>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-4 p-3 md:p-4">

      <Panel tools={<>
        <Facts className="mr-auto" items={[{ label: translate("dashboard:totalProjects"), value: deletedProjects.length }]} />
        <Input type="search" className="w-full sm:w-72" aria-label={translate("dashboard:searchDeletedProjects")} placeholder={translate("dashboard:searchDeletedProjects")}
          value={searchTerm} onChange={(e) => setSearchTerm(e.target.value)} />
      </>}>
        {!filteredProjects.length ? <EmptyRow title={translate(searchTerm ? "common:noMatchingProjects" : "dashboard:recycleBinIsEmpty")}
          hint={translate(searchTerm ? "dashboard:tryChangingYourSearch" : "dashboard:thereAreNoDeletedProjectsInTheRecycleBin")} />
        : <div className="overflow-x-auto"><table className="cyber-table">
          <thead><tr>
            <th scope="col">{translate("common:project")}</th>
            <th scope="col" className="max-lg:hidden">{translate("common:source")}</th>
            <th scope="col" className="max-md:hidden">{translate("projects:owner")}</th>
            <th scope="col" className="!text-right max-sm:hidden">{translate("dashboard:deletedOn")}</th>
            <th scope="col"><span className="sr-only">{translate("auth:actions")}</span></th>
          </tr></thead>
          <tbody>{filteredProjects.map(project => <tr key={project.id}>
            <td className="min-w-36 max-w-96"><strong className="font-semibold">{project.name}</strong>
              {project.description && <span className="line-clamp-1 text-muted-foreground">{project.description}</span>}</td>
            <td className="max-w-72 truncate text-muted-foreground max-lg:hidden">{isRepositoryProject(project) && project.repository_url ? project.repository_url.replace("https://", "") : getSourceTypeBadge(project.source_type)}</td>
            <td className="max-md:hidden">{project.owner?.full_name || translate("common:unknown")}</td>
            <td className="whitespace-nowrap text-right tabular-nums text-muted-foreground max-sm:hidden">{project.updated_at ? formatDate(project.updated_at) : "—"}</td>
            <td><div className="flex flex-wrap justify-end gap-1">
              <Button size="sm" variant="outline" onClick={() => handleRestoreClick(project)}>{translate("common:restore")}</Button>
              <Button size="sm" variant="ghost" className="text-destructive" onClick={() => handlePermanentDeleteClick(project)}>{translate("dashboard:permanentlyDelete")}</Button>
            </div></td>
          </tr>)}</tbody>
        </table></div>}
      </Panel>

      {/* Restore Dialog */}
      <AlertDialog open={showRestoreDialog} onOpenChange={setShowRestoreDialog}>
        <AlertDialogContent className="cyber-card p-0 cyber-dialog max-w-md !fixed">
          <AlertDialogHeader className="cyber-card-header">
            <RotateCcw className="w-5 h-5 text-emerald-700 dark:text-emerald-400" />
            <AlertDialogTitle className="text-lg font-semibold text-foreground">
              {translate("dashboard:restoreProject")}
            </AlertDialogTitle>
          </AlertDialogHeader>
          <AlertDialogDescription className="p-6 text-muted-foreground">
            {translate("dashboard:restoreProjectPrompt", { name: selectedProject?.name })}
            <br /><br />
            {translate("dashboard:theProjectWillReappearInTheProjectsListWith")}
          </AlertDialogDescription>
          <AlertDialogFooter className="p-4 border-t border-border flex gap-3">
            <AlertDialogCancel className="cyber-btn-outline">{translate("common:cancel")}</AlertDialogCancel>
            <AlertDialogAction
              onClick={handleConfirmRestore}
              className="cyber-btn-primary bg-emerald-600 hover:bg-emerald-500 border-emerald-500"
            >
              {translate("dashboard:confirmRestore")}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>

      {/* Permanent Delete Dialog */}
      <AlertDialog open={showPermanentDeleteDialog} onOpenChange={setShowPermanentDeleteDialog}>
        <AlertDialogContent className="cyber-card p-0 cyber-dialog max-w-md !fixed">
          <AlertDialogHeader className="p-4 border-b border-rose-500/30 bg-rose-500/10 flex flex-row items-center gap-2">
            <AlertTriangle className="w-5 h-5 text-rose-700 dark:text-rose-400" />
            <AlertDialogTitle className="text-lg font-semibold text-rose-700 dark:text-rose-400">
              {translate("dashboard:permanentlyDeleteProject")}
            </AlertDialogTitle>
          </AlertDialogHeader>
          <AlertDialogDescription className="p-6 text-muted-foreground">
            {translate("dashboard:deleteProjectPrompt", { name: selectedProject?.name })}
            <br /><br />
            <div className="bg-rose-500/10 border border-rose-500/30 p-4 rounded">
              <p className="text-rose-700 dark:text-rose-400 font-semibold mb-2 flex items-center">
                <AlertTriangle className="w-4 h-4 mr-2" />
                {translate("dashboard:thisActionCannotBeUndone")}
              </p>
              <ul className="list-disc list-inside text-rose-700 dark:text-rose-300/90 space-y-1 text-xs">
                <li>{translate("dashboard:projectDataWillBePermanentlyDeleted")}</li>
                <li>{translate("dashboard:relatedAuditTasksMayBeAffected")}</li>
                <li>{translate("dashboard:recoveryWillBeImpossible")}</li>
              </ul>
            </div>
          </AlertDialogDescription>
          <AlertDialogFooter className="p-4 border-t border-border flex gap-3">
            <AlertDialogCancel className="cyber-btn-outline">{translate("common:cancel")}</AlertDialogCancel>
            <AlertDialogAction
              onClick={handleConfirmPermanentDelete}
              className="cyber-btn-primary bg-rose-600 hover:bg-rose-500 border-rose-500"
            >
              {translate("dashboard:confirmPermanentDeletion")}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
