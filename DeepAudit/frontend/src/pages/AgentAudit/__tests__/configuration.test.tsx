import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { api } from "@/shared/config/database";
import CreateAgentTaskDialog from "@/components/agent/CreateAgentTaskDialog";
import * as zip from "@/shared/utils/zipStorage";

vi.mock("@/shared/context/AuthContext", () => ({ useAuth: () => ({ user: { id: "owner", role: "member" } }) }));
vi.mock("@/shared/config/database", () => ({ api: { getProjects: vi.fn(), getProjectBranches: vi.fn() } }));
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

describe("v2 task configuration", () => {
  it("excludes viewer projects and lets a member use only the stored archive", async () => {
    const item = {
      id: "zip", name: "Stored", source_type: "zip" as const, default_branch: "main", owner_id: "other",
      programming_languages: "[]", is_active: true, created_at: "", updated_at: "",
    };
    vi.mocked(api.getProjects).mockResolvedValue([
      { ...item, current_user_role: "member" },
      { ...item, id: "read-only", name: "Read only", current_user_role: "viewer" },
    ]);
    vi.spyOn(zip, "getZipFileInfo").mockResolvedValue({ has_file: true, original_filename: "ready.zip" });
    const save = vi.fn().mockResolvedValue({ id: "task" });
    render(<MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <CreateAgentTaskDialog open onOpenChange={vi.fn()} createStaticTask={save} />
    </MemoryRouter>);
    const user = userEvent.setup();
    await user.click(screen.getByRole("combobox", { name: "Projet" }));
    const option = await screen.findByRole("option", { name: "Stored" });
    expect(screen.queryByRole("option", { name: "Read only" })).toBeNull();
    await user.click(option);
    expect(await screen.findByText("ready.zip")).toBeVisible();
    expect(document.querySelector('input[type="file"]')).toBeNull();
    await user.click(screen.getByRole("button", { name: "Créer et lancer l'audit" }));
    expect(save).toHaveBeenCalledWith(expect.objectContaining({ project_id: "zip" }));
  });

  it("defaults to an unlimited deep scan and preserves the selected branch, engine and scope", async () => {
    vi.mocked(api.getProjects).mockResolvedValue([{
      id: "project", name: "Example", source_type: "repository", default_branch: "main", owner_id: "owner",
      repository_url: "https://example.test/project", programming_languages: "TypeScript", is_active: true, created_at: "", updated_at: "",
    }]);
    vi.mocked(api.getProjectBranches).mockResolvedValue({ branches: ["release"], default_branch: "release" });
    const save = vi.fn().mockResolvedValue({ id: "static-task" });
    render(<MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <CreateAgentTaskDialog open onOpenChange={vi.fn()} createStaticTask={save} />
    </MemoryRouter>);
    const user = userEvent.setup();
    expect(await screen.findByRole("radio", { name: /Moteur standard/ })).toBeChecked();
    expect(screen.queryByText("Niveau d'audit")).toBeNull();
    expect(screen.getByText("Les analyses approfondies couvrent tout le dépôt et les variantes associées. Mettez le budget de tokens ou le délai à 0 pour une utilisation illimitée.")).toBeVisible();
    const concurrency = screen.getByLabelText("Parallélisme maximal");
    expect(concurrency).toHaveValue(6);
    expect(concurrency).toHaveAttribute("min", "1");
    expect(concurrency).toHaveAttribute("max", "16");
    const budget = screen.getByLabelText("Budget de tokens");
    expect(budget).toHaveValue(0);
    expect(budget).toHaveAttribute("min", "0");
    const timeout = screen.getByLabelText("Délai maximal (secondes)");
    expect(timeout).toHaveValue(0);
    expect(timeout).toHaveAttribute("min", "0");
    expect(timeout).toBeValid();
    await waitFor(() => expect(vi.mocked(api.getProjects)).toHaveBeenCalled());
    await user.click(screen.getByRole("combobox", { name: "Projet" }));
    await user.click(await screen.findByRole("option", { name: "Example" }));
    await screen.findByText("release");
    await user.click(screen.getByRole("radio", { name: /CodeQL/ }));
    expect(screen.getByRole("link", { name: /Conditions de licence/ })).toBeVisible();
    expect(budget).toBeValid();
    await user.click(screen.getByText("Détails de la tâche et périmètre d'audit"));
    fireEvent.change(screen.getByLabelText("Fichiers cibles (un chemin par ligne)"), { target: { value: "src/a,b.ts\nsrc/b.ts\nsrc/b.ts" } });
    fireEvent.change(screen.getByLabelText("Types de vulnérabilités ciblés (un par ligne)"), { target: { value: "weak_crypto" } });
    await user.click(screen.getByRole("button", { name: "Créer et lancer l'audit" }));
    await waitFor(() => expect(save).toHaveBeenCalledTimes(1));
    expect(save.mock.calls[0][0]).toEqual({
      project_id: "project", name: "Audit par agents de Example", description: undefined, branch_name: "release",
      engine_mode: "deep_codeql", max_concurrency: 6, token_budget: 0, timeout_seconds: 0,
      target_files: ["src/a,b.ts", "src/b.ts"], target_vulnerabilities: ["weak_crypto"],
      exclude_patterns: ["node_modules/**", ".git/**", "dist/**", "build/**", "*.log"],
    });
  });
});
