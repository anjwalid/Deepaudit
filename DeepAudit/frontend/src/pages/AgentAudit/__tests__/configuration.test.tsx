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
    await user.click(screen.getByRole("button", { name: "Lancer l'audit" }));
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
    expect(await screen.findByRole("radio", { name: /Normal/ })).toBeChecked();
    expect(screen.queryByText("Niveau d'audit")).toBeNull();
    // Deux choix visibles ; le reste est rangé.
    expect(screen.getByRole("radio", { name: /^Approfondi\s*En plus/ })).toBeVisible();
    expect(screen.getByText("Options avancées").closest("details")).not.toHaveAttribute("open");
    expect(screen.getByText("6 agents en même temps, sans limite de tokens")).toBeVisible();
    await user.click(screen.getByText("Options avancées"));
    const concurrency = screen.getByLabelText("Agents en même temps");
    expect(concurrency).toHaveValue(6);
    expect(concurrency).toHaveAttribute("min", "1");
    expect(concurrency).toHaveAttribute("max", "16");
    const budget = screen.getByLabelText("Limite de tokens (0 = sans limite)");
    expect(budget).toHaveValue(0);
    expect(budget).toHaveAttribute("min", "0");
    const timeout = screen.getByLabelText("Durée maximale en secondes (0 = sans limite)");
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
    fireEvent.change(screen.getByLabelText("Analyser seulement ces fichiers (un chemin par ligne)"), { target: { value: "src/a,b.ts\nsrc/b.ts\nsrc/b.ts" } });
    fireEvent.change(screen.getByLabelText("Chercher seulement ces types de failles (un par ligne)"), { target: { value: "weak_crypto" } });
    await user.click(screen.getByRole("button", { name: "Lancer l'audit" }));
    await waitFor(() => expect(save).toHaveBeenCalledTimes(1));
    expect(save.mock.calls[0][0]).toEqual({
      project_id: "project", name: "Audit par agents de Example", description: undefined, branch_name: "release",
      engine_mode: "deep_codeql", verification_level: "sandbox", max_concurrency: 6, token_budget: 0, timeout_seconds: 0,
      target_files: ["src/a,b.ts", "src/b.ts"], target_vulnerabilities: ["weak_crypto"],
      exclude_patterns: ["node_modules/**", ".git/**", "dist/**", "build/**", "*.log"],
    });
  });
});
