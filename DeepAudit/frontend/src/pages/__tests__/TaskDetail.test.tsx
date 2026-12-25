import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { api } from "@/shared/config/database";
import type { AuditIssue, AuditTask, Project } from "@/shared/types";
import { getProjectCapabilities } from "@/shared/utils/permissions";
import { ProjectIssuesTab } from "../project-detail/components/ProjectIssuesTab";
import TaskDetail from "../TaskDetail";

vi.mock("@/shared/context/AuthContext", () => ({ useAuth: () => ({ user: { id: "me", role: "member" } }) }));

const project: Project = {
  id: "project", name: "Code", source_type: "repository", is_active: true, owner_id: "owner",
  default_branch: "main", programming_languages: "[]", created_at: "", updated_at: "", current_user_role: "member",
};

const task: AuditTask = {
  id: "task", project_id: "project", task_type: "repository", status: "completed",
  exclude_patterns: "[]", scan_config: "{}", total_files: 5, scanned_files: 5, total_lines: 100,
  issues_count: 5, quality_score: 80, created_by: "owner", created_at: "2026-01-01",
};

function issue(id: string, fields: Partial<AuditIssue>): AuditIssue {
  return {
    id, task_id: task.id, title: id, file_path: "src/main.ts", severity: "high", issue_type: "bug",
    status: "open", created_at: task.created_at, ...fields,
  };
}

const issues = [
  issue("Bounds check", { file_path: "src/ledger.ts", description: "Decimal precision",
    code_snippet: "MAX_TOTAL", severity: "critical", issue_type: "security" }),
  issue("Retry guard", { issue_type: "security", status: "suspicious" }),
  issue("Missing counter", {}),
  issue("Spacing", { severity: "medium", issue_type: "style", status: "confirmed" }),
  issue("Slow loop", { severity: "low", issue_type: "performance", status: "resolved" }),
];

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

function renderTask(rows = issues, data = task) {
  vi.spyOn(api, "getAuditTaskById").mockResolvedValue(data);
  vi.spyOn(api, "getProjectById").mockResolvedValue(project);
  const getIssues = vi.spyOn(api, "getAuditIssues").mockResolvedValue(rows);
  render(<MemoryRouter initialEntries={["/tasks/task"]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
    <Routes><Route path="/tasks/:id" element={<TaskDetail />} /></Routes>
  </MemoryRouter>);
  return getIssues;
}

it.each([
  ["viewer", "me", false, false],
  ["member", "me", true, true],
  ["member", "other", false, true],
  ["admin", "other", true, true],
] as const)("applies embedded permissions to %s, creator=%s", async (role, created_by, cancel, triage) => {
  const capabilities = getProjectCapabilities({ ...project, current_user_role: role }, null);
  renderTask([issues[0]], { ...task, status: "running", created_by, project: { ...project, capabilities } });
  expect(await screen.findByRole("heading", { name: "Bounds check" })).toBeVisible();
  expect(api.getProjectById).not.toHaveBeenCalled();
  expect(!!screen.queryByRole("button", { name: "Annuler la tâche" })).toBe(cancel);
  expect(!!screen.queryByRole("button", { name: "En attente" })).toBe(triage);
  expect(screen.getByRole("combobox", { name: "Statut de tri" })).toBeVisible();
});

function tabLabels() {
  return screen.getAllByRole("tab").map(tab => tab.textContent);
}

it("combines type, triage and keyword filters and recounts every severity tab", async () => {
  const user = userEvent.setup();
  const getIssues = renderTask();
  const search = await screen.findByRole("searchbox");
  const allTabs = ["Tous (5)", "Critiques (1)", "Élevés (2)", "Moyens (1)", "Faibles (1)"];
  expect(tabLabels()).toEqual(allTabs);

  await user.click(screen.getByRole("combobox", { name: "Type de problème" }));
  await user.click(screen.getByRole("option", { name: "Sécurité" }));
  expect(tabLabels()).toEqual(["Tous (2)", "Critiques (1)", "Élevés (1)", "Moyens (0)", "Faibles (0)"]);
  expect(screen.queryByRole("heading", { name: "Missing counter" })).toBeNull();

  await user.click(screen.getByRole("combobox", { name: "Statut de tri" }));
  await user.click(screen.getByRole("option", { name: "En attente" }));
  expect(tabLabels()).toEqual(["Tous (1)", "Critiques (1)", "Élevés (0)", "Moyens (0)", "Faibles (0)"]);
  expect(screen.queryByRole("heading", { name: "Retry guard" })).toBeNull();

  await user.type(search, "  max_total  ");
  expect(screen.getByRole("heading", { name: "Bounds check" })).toBeVisible();
  expect(screen.getByText("Filtres actifs (3)")).toBeVisible();
  await user.click(screen.getByRole("tab", { name: "Élevés (0)" }));
  expect(screen.getByText("Aucun constat ne correspond à ces filtres")).toBeVisible();
  expect(screen.getByText("Filtres actifs (4)")).toBeVisible();

  await user.click(screen.getByRole("button", { name: "Effacer les filtres" }));
  expect(search).toHaveValue("");
  expect(screen.getByRole("tab", { name: "Tous (5)" })).toHaveAttribute("aria-selected", "true");
  expect(tabLabels()).toEqual(allTabs);
  expect(screen.getAllByRole("heading", { level: 4 })).toHaveLength(5);
  expect(screen.queryByRole("button", { name: "Effacer les filtres" })).toBeNull();
  expect(getIssues).toHaveBeenCalledTimes(1);
});

it("searches titles, paths, descriptions and code case-insensitively", async () => {
  renderTask([...issues, issue("legacy", { title: "", message: "Archived diagnostic" })]);
  const search = await screen.findByRole("searchbox");
  for (const term of ["BOUNDS", "LEDGER", "precision", "max_total"]) {
    fireEvent.change(search, { target: { value: term } });
    expect(screen.getByRole("tab", { name: "Tous (1)" })).toBeVisible();
    expect(screen.getByRole("heading", { name: "Bounds check" })).toBeVisible();
  }
  fireEvent.change(search, { target: { value: "ARCHIVED" } });
  expect(screen.getByRole("heading", { name: "Archived diagnostic" })).toBeVisible();
  fireEvent.change(search, { target: { value: "absent" } });
  expect(screen.getByRole("tab", { name: "Tous (0)" })).toBeVisible();
  expect(screen.getByText("Aucun constat ne correspond à ces filtres")).toBeVisible();
});

it("persists confirmed and suspicious and reapplies the active status filter after refresh", async () => {
  const user = userEvent.setup();
  const original = issues[0];
  const getIssues = renderTask([original]);
  const update = vi.spyOn(api, "updateAuditIssue").mockImplementation(async (_task, _id, changes) => {
    const updated = { ...original, ...changes };
    getIssues.mockResolvedValue([updated]);
    return updated;
  });

  await user.click(await screen.findByRole("button", { name: "En attente" }));
  expect(api.getProjectById).toHaveBeenCalledWith(task.project_id);
  await user.click(screen.getByRole("menuitem", { name: "Confirmé" }));
  expect(update).toHaveBeenCalledWith(task.id, original.id, { status: "confirmed" });
  expect(await screen.findByRole("button", { name: "Confirmé" })).toBeVisible();

  await user.click(screen.getByRole("combobox", { name: "Statut de tri" }));
  await user.click(screen.getByRole("option", { name: "Confirmé" }));
  await user.click(screen.getByRole("button", { name: "Confirmé" }));
  await user.click(screen.getByRole("menuitem", { name: "Suspect" }));
  expect(update).toHaveBeenCalledWith(task.id, original.id, { status: "suspicious" });
  expect(await screen.findByRole("tab", { name: "Critiques (0)" })).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Effacer les filtres" }));
  expect(screen.getByRole("button", { name: "Suspect" })).toBeVisible();
});

it("offers the same file scan triage actions in the project issue list", async () => {
  const user = userEvent.setup();
  const problem = { ...issues[0], kind: "audit" as const, status: "confirmed" };
  const onStatusChange = vi.fn();
  render(<MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
    <ProjectIssuesTab hasAnyTasks loading={false} latestProblems={[problem]} formatDate={value => value}
      issuesSummary={{ completedAuditTasksCount: 1, completedAgentTasksCount: 0, fetchedAuditTasksCount: 1,
        fetchedAgentTasksCount: 0, isLimited: false, maxTasks: 20 }} onStatusChange={onStatusChange} />
  </MemoryRouter>);
  await user.click(screen.getByRole("button", { name: "Confirmé" }));
  expect(screen.getAllByRole("menuitem").map(item => item.textContent)).toEqual(["Restaurer", "Confirmé", "Suspect", "Faux positif", "Résolu"]);
  await user.click(screen.getByRole("menuitem", { name: "Suspect" }));
  expect(onStatusChange).toHaveBeenCalledWith(problem, "suspicious");
});
