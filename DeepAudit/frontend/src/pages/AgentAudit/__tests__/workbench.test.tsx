import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Suspense } from "react";
import { MemoryRouter, Route, Routes, useRoutes } from "react-router-dom";
import routes from "@/app/routes";
import i18n from "@/i18n";
import * as api from "@/shared/api/agentTasks";
import { api as projects } from "@/shared/api/database";
import type { Project } from "@/shared/types";
import { SessionExpiredError } from "@/shared/api/serverClient";
import { finding, task, treeNodes } from "./fixtures";
import AgentAuditPage from "../index";
import { useAgentAuditState } from "../hooks/useAgentAuditState";
import { MAX_TRACE_ROWS } from "../trace";
import { EvidenceChainViewer } from "../components/FindingsPanel";
import { elapsedTime, findingGroup, isV2Task, locationLabel, orderedEvidence, percent, tierLabel, verdictLabel } from "../workbench";

vi.mock("@/shared/context/AuthContext", () => ({ useAuth: () => ({ user: { id: "me", role: "member" } }) }));
vi.mock("@/shared/api/database", () => ({ api: { getProjectById: vi.fn() } }));
const project: Project = {
  id: "project", name: "Code", source_type: "repository", is_active: true, owner_id: "owner",
  default_branch: "main", programming_languages: "[]", created_at: "", updated_at: "", current_user_role: "member",
};

vi.mock("@/shared/api/agentTasks", async importOriginal => ({
  ...await importOriginal<typeof api>(),
  getAgentTask: vi.fn(), getAgentFindings: vi.fn(), getAgentTree: vi.fn(), getAgentSlices: vi.fn(),
  getAgentBlackboard: vi.fn(), getAgentHandoffs: vi.fn(), getAgentSignals: vi.fn(), getAgentEvents: vi.fn(), listAgentEvents: vi.fn(), updateAgentFinding: vi.fn(),
  streamAgentEvents: vi.fn(), resumeAgentTask: vi.fn(),
}));
afterEach(cleanup);

describe("audit presentation", () => {
  it("treats unversioned records as historical, including previously verified findings", () => {
    expect(isV2Task({})).toBe(false);
    expect(isV2Task(task({ engine_version: "v1" }))).toBe(false);
    expect(isV2Task(task())).toBe(true);
    expect(findingGroup(finding({ is_verified: true }), true)).toBe("confirmed");
    expect(findingGroup(finding({ is_verified: true }), false)).toBe("review");
    expect(tierLabel(undefined, true)).toBe("Legacy v1");
  });

  it("requires both a confirmed tier and a positive Critic verdict", () => {
    for (const tier of ["tier_a_poc", "tier_b_script", "tier_c_static"] as const) {
      for (const verdict of ["accepted", "downgraded"] as const) {
        expect(findingGroup(finding({ verification_tier: tier, critic_verdict: verdict }), false)).toBe("confirmed");
      }
      expect(findingGroup(finding({ verification_tier: tier, critic_verdict: null }), false)).toBe("review");
      expect(findingGroup(finding({ verification_tier: tier, critic_verdict: "rejected_fp" }), false)).toBe("rejected");
    }
    expect(tierLabel("tier_b_script")).toContain("Niveau B");
    expect(tierLabel("unverified")).toBe("En attente de vérification");
    expect(verdictLabel("rejected_fp")).toBe("Faux positif rejeté");
    expect(verdictLabel(null)).toBe("En attente de revue");
    expect(percent(0, 0)).toBeNull();
    expect(percent(11, 10)).toBe(100);
    expect(percent(1, 4)).toBe(25);
    expect(elapsedTime(task(), 0)).toBe("1m 5s");
    expect(elapsedTime(task({ started_at: null }), 0)).toBe("—");
  });

  it("orders cross-file evidence without mutating it and expands escaped, numbered source", async () => {
    const steps = [
      { step: 2, role: "sink", file_path: "b.ts", line_start: 12, line_end: 13, code_snippet: "const text = '<input>';\nreturn text;" },
      { step: 1, role: "source", file_path: "a.ts", line_start: 2, line_end: 2, symbol: "name", explanation: "传入字段" },
    ];
    expect(orderedEvidence(steps).map(item => item.step)).toEqual([1, 2]);
    expect(steps[0].step).toBe(2);
    expect(locationLabel(null)).toBe("");
    expect(locationLabel("a.ts", 2, 2)).toBe("a.ts:2");
    render(<EvidenceChainViewer steps={steps} />);
    const entries = screen.getAllByRole("listitem");
    expect(entries[0]).toHaveTextContent("Source");
    expect(entries[1]).toHaveTextContent("b.ts:12-13");
    const summary = screen.getByText("Voir le code");
    await userEvent.click(summary);
    expect(summary.parentElement).toHaveAttribute("open");
    expect(within(entries[1]).getByText("13")).toBeVisible();
    expect(entries[1].querySelector("input")).toBeNull();
  });

  it("adds only the unsampled part of an active run and freezes the clock while paused", () => {
    const resumed = task({ status: "running", completed_at: null, active_duration_ms: 65_750,
      run_started_at: "2026-01-03T00:00:00Z" });
    const start = Date.parse(resumed.run_started_at!);
    expect(elapsedTime(resumed, start - 1000)).toBe("1m 5s");
    expect(elapsedTime(resumed, start + 2500)).toBe("1m 8s");
    const sampled = { ...resumed, active_duration_ms: 68_250, run_started_at: new Date(start + 2500).toISOString() };
    expect(elapsedTime(sampled, start + 3250)).toBe("1m 9s");
    for (const status of ["paused", "cancelled", "completed", "failed"]) {
      expect(elapsedTime({ ...sampled, status }, start + 86_400_000)).toBe("1m 8s");
    }
    expect(elapsedTime(task({ active_duration_ms: 0 }), start)).toBe("0s");
    expect(elapsedTime(task({ engine_version: "v1", active_duration_ms: null }), start)).toBe("1m 5s");
  });
});

const renderTask = () => render(<MemoryRouter initialEntries={["/agent-audit/task"]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
  <Routes><Route path="/agent-audit/:taskId" element={<AgentAuditPage />} /></Routes>
</MemoryRouter>);

function recorded(sequence: number, message: string, fields: Partial<api.AgentEvent> = {}): api.AgentEvent {
  return { id: String(sequence), task_id: "task", event_type: "info", phase: null, sequence, message,
    tool_name: null, tool_duration_ms: null, finding_id: null, timestamp: "2026-01-01T00:00:00Z", ...fields };
}

describe("workbench route", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(projects.getProjectById).mockResolvedValue(project);
    vi.mocked(api.getAgentTask).mockResolvedValue(task());
    vi.mocked(api.getAgentFindings).mockResolvedValue([finding({ is_verified: true })]);
    vi.mocked(api.getAgentEvents).mockResolvedValue([]);
    vi.mocked(api.getAgentTree).mockResolvedValue({
      task_id: "task", root_agent_id: "one", total_agents: 1, running_agents: 0,
      completed_agents: 1, failed_agents: 0, total_findings: 1,
      nodes: treeNodes([{ agent_id: "one", agent_name: "Review Agent", role: "critic", slice_id: "slice" }]),
    });
    vi.mocked(api.getAgentSlices).mockResolvedValue([]);
    vi.mocked(api.getAgentSignals).mockResolvedValue([]);
    vi.mocked(api.getAgentBlackboard).mockResolvedValue([]);
  });

  it.each(["viewer", "unavailable"])("keeps a failed audit readable without mutation controls for %s", async access => {
    vi.mocked(projects.getProjectById).mockResolvedValue(access === "viewer" ? { ...project, current_user_role: "viewer" } : null);
    vi.mocked(api.getAgentTask).mockResolvedValue(task({ status: "failed" }));
    renderTask();
    await userEvent.click(await screen.findByRole("tab", { name: "Constats et chaînes de preuves" }));
    expect(await screen.findByText("校验缺失")).toBeVisible();
    expect(projects.getProjectById).toHaveBeenCalledWith("project");
    expect(screen.queryByRole("button", { name: "Reprendre au point de contrôle" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Confirmer la vulnérabilité" })).toBeNull();
  });

  it.each([
    ["member", "me", true], ["member", "other", false], ["member", null, false],
    ["viewer", "me", false], ["admin", "other", true],
  ] as const)("gates stopping a running task for %s, creator=%s", async (role, created_by, allowed) => {
    vi.mocked(projects.getProjectById).mockResolvedValue({ ...project, current_user_role: role });
    const running = { ...task({ status: "running" }), created_by };
    vi.mocked(api.getAgentTask).mockResolvedValue(running);
    vi.mocked(api.streamAgentEvents).mockImplementation(async function* (_id, _after, signal, onOpen) {
      onOpen?.();
      await new Promise(resolve => signal?.addEventListener("abort", resolve, { once: true }));
    });
    renderTask();
    await screen.findByText("Connecté");
    expect(!!screen.queryByRole("button", { name: "Arrêter la tâche" })).toBe(allowed);
  });

  it.each(["/", "/agent-audit", "/agent-audit/task"])("loads the matching audit page at %s", async path => {
    function AppRoutes() { return useRoutes(routes); }
    render(<MemoryRouter initialEntries={[path]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <Suspense fallback={null}><AppRoutes /></Suspense>
    </MemoryRouter>);
    if (path.endsWith("/task")) expect(await screen.findByRole("tab", { name: "Trace en direct" })).toBeVisible();
    else expect(await screen.findByRole("button", { name: "Nouvel audit" })).toBeVisible();
  });

  it("follows a finding across agents in the diagram, then opens its evidence", async () => {
    vi.mocked(api.getAgentFindings).mockResolvedValue([finding({ candidate_id: "cand", is_verified: true })]);
    vi.mocked(api.getAgentTree).mockResolvedValue({
      task_id: "task", root_agent_id: "orchestrator", total_agents: 3, running_agents: 1, completed_agents: 2, failed_agents: 0, total_findings: 1,
      nodes: treeNodes([
        { agent_id: "hunter-1", agent_name: "Paiements", role: "hunter" }, { agent_id: "hunter-2", agent_name: "Cache", role: "hunter" },
        { agent_id: "critic-3", role: "critic", status: "running" },
      ]),
    });
    vi.mocked(api.getAgentHandoffs).mockResolvedValue({ planned_slices: [], findings: [{
      finding_id: "cand", title: "Montant modifiable", severity: "high", found_by: "hunter-1", reviewed_by: "critic-3", verdict: null,
      verified_by: null, verification_status: null, verification_tier: null,
    }] });
    renderTask();
    await userEvent.click(await screen.findByRole("tab", { name: "Schéma" }));
    const hunters = within(await screen.findByRole("region", { name: "Chasseurs" }));
    const found = await hunters.findByRole("button", { name: "Suivre la faille : Montant modifiable" });
    expect(hunters.getByText("1 zone sans faille").closest("details")).not.toHaveAttribute("open");
    expect(within(screen.getByRole("region", { name: "Critic" })).getByRole("button", { name: /Montant modifiable, Examen en cours/ })).toBeVisible();
    await userEvent.click(found);
    expect(found).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(screen.getByRole("button", { name: "Voir la chaîne de preuves" }));
    expect(screen.getByRole("tab", { name: "Constats et chaînes de preuves" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByText("校验缺失")).toBeVisible();
  });

  it("shows the rerun label on a superseded tree node", async () => {
    vi.mocked(api.getAgentTree).mockResolvedValue({
      task_id: "task", root_agent_id: "old", total_agents: 1, running_agents: 0, completed_agents: 0,
      failed_agents: 0, total_findings: 0, nodes: treeNodes([{ agent_id: "old", agent_name: "Hunter", status: "superseded" }]),
    });
    renderTask();
    expect(within(await screen.findByRole("button", { name: /Hunter.*Relancé/ })).getByText("Relancé")).toBeVisible();
  });

  it.each([
    [null, "Moteur standard / Analyse approfondie de tout le dépôt"],
    [["src/a.ts", "src/b.ts"], "Moteur standard / Analyse approfondie ciblée (2 fichiers)"],
  ] as const)("shows the v2 review scope for %j", async (files, label) => {
    vi.mocked(api.getAgentTask).mockResolvedValue(task({ audit_profile: "quick", target_files: files && [...files] }));
    renderTask();
    expect(await screen.findByText(label)).toBeVisible();
  });

  it.each(["completed", "running", "failed"])("renders historical %s findings, tree and events read-only without querying v2 collections", async status => {
    vi.mocked(api.getAgentTask).mockResolvedValue(task({ engine_version: "v1", status }));
    vi.mocked(api.getAgentEvents).mockResolvedValue([{
      id: "history", task_id: "task", event_type: "phase_start", phase: null, sequence: 1, message: "历史执行事件",
      metadata: { agent_name: "Review Agent" }, tool_name: null, tool_duration_ms: null, finding_id: null, timestamp: "2026-01-01T00:00:00Z",
    }, recorded(2, "其他 Agent 的记录", { agent_id: "two" })]);
    renderTask();
    expect(await screen.findByText("Ancien enregistrement v1 (lecture seule)")).toBeVisible();
    expect(screen.getByRole("tab", { name: "Trace en direct" })).toHaveAttribute("aria-selected", "true");
    expect(await screen.findByText("Relecture de l'historique")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Arrêter la tâche" })).toBeNull();
    await userEvent.click(screen.getByRole("tab", { name: "Constats et chaînes de preuves" }));
    expect(await screen.findByText("校验缺失")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Confirmer la vulnérabilité" })).toBeNull();
    expect(screen.queryByRole("tab", { name: "Tranches d'audit" })).toBeNull();
    expect(screen.queryByRole("tab", { name: "Surface d'attaque et tableau partagé" })).toBeNull();
    expect(screen.queryByRole("tab", { name: "Réserve de signaux SAST" })).toBeNull();
    expect(api.getAgentSlices).not.toHaveBeenCalled();
    expect(api.getAgentBlackboard).not.toHaveBeenCalled();
    expect(api.getAgentSignals).not.toHaveBeenCalled();
    expect(api.streamAgentEvents).not.toHaveBeenCalled();
    expect(screen.queryByRole("button", { name: "Reprendre au point de contrôle" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: /Review Agent/ }));
    expect(screen.getByRole("tab", { name: "Trace en direct" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByLabelText("Filtrer par agent")).toHaveValue("one");
    expect(screen.getByText("历史执行事件")).toBeVisible();
    expect(screen.getByRole("heading", { name: "Détails de l'agent" })).toBeVisible();
    expect(screen.queryByText("其他 Agent 的记录")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Retour" }));
    expect(screen.getByRole("heading", { name: "Arbre d'exécution des agents" })).toBeVisible();
    expect(screen.getByLabelText("Filtrer par agent")).toHaveValue("");
    expect(screen.getByText("其他 Agent 的记录")).toBeVisible();
    await userEvent.selectOptions(screen.getByLabelText("Filtrer par agent"), "two");
    expect(screen.getByRole("heading", { name: "Détails de l'agent" })).toBeVisible();
    expect(screen.queryByText("历史执行事件")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Effacer les filtres" }));
    expect(screen.getByLabelText("Filtrer par agent")).toHaveValue("");
  });

  it.each(["failed", "cancelled", "paused", "completed"])("offers checkpoint resume for an incomplete v2 %s task", async status => {
    vi.mocked(api.getAgentTask).mockResolvedValue(task({ status, slices_completed: status === "completed" ? 0 : 4 }));
    renderTask();
    expect(await screen.findByRole("button", { name: "Reprendre au point de contrôle" })).toBeEnabled();
  });

  it("offers resume after a failed slice on a partially completed task", async () => {
    vi.mocked(api.getAgentSlices).mockResolvedValue([{
      id: "s", task_id: "task", slice_key: "s", slice_type: "entrypoint_module", title: "Slice", priority: "P1",
      target_files: [], entry_points: [], signal_ids: [], status: "failed", assigned_agent_id: null,
      findings_count: 0, duration_ms: 0,
    }]);
    renderTask();
    expect(await screen.findByRole("button", { name: "Reprendre au point de contrôle" })).toBeEnabled();
  });

  it("returns from history to live at the last durable sequence after a manual resume", async () => {
    vi.mocked(api.getAgentTask).mockResolvedValue(task({ status: "failed" }));
    vi.mocked(api.getAgentEvents).mockResolvedValueOnce([recorded(9, "原有记录")]).mockResolvedValue([]);
    vi.mocked(api.resumeAgentTask).mockImplementation(async () => {
      vi.mocked(api.getAgentTask).mockResolvedValue(task({ status: "running", completed_at: null }));
      return { message: "ok", task_id: "task" };
    });
    vi.mocked(api.streamAgentEvents).mockImplementation(async function* (_id, _cursor, signal, onOpen) {
      onOpen?.();
      yield recorded(9, "原有记录");
      yield recorded(10, "恢复后的记录");
      await new Promise(resolve => signal?.addEventListener("abort", resolve, { once: true }));
    });
    renderTask();
    expect(await screen.findByText("原有记录")).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: "Reprendre au point de contrôle" }));
    expect(await screen.findByText("恢复后的记录")).toBeVisible();
    expect(api.resumeAgentTask).toHaveBeenCalledWith("task");
    expect(api.streamAgentEvents).toHaveBeenCalledWith("task", 9, expect.any(AbortSignal), expect.any(Function));
    expect(screen.getAllByText("原有记录")).toHaveLength(1);
    expect(screen.queryByRole("button", { name: "Reprendre au point de contrôle" })).toBeNull();
  });

  it("recovers from a process crash after a live-only delta", async () => {
    vi.mocked(api.getAgentTask).mockResolvedValue(task({ status: "running" }));
    const cursors: (number | undefined)[] = [];
    vi.mocked(api.streamAgentEvents).mockImplementation(async function* (_id, cursor, signal, onOpen) {
      cursors.push(cursor);
      onOpen?.();
      if (cursors.length === 1) {
        yield recorded(1, "已保存");
        yield recorded(2, "进行中", { event_type: "thinking_delta" });
      } else {
        yield recorded(2, "从检查点继续");
      }
      await new Promise(resolve => signal?.addEventListener("abort", resolve, { once: true }));
    });
    const { result } = renderHook(() => useAgentAuditState("task"));
    await waitFor(() => expect(result.current.trace.rows).toHaveLength(2));
    vi.mocked(api.getAgentTask).mockResolvedValue(task({ status: "failed" }));
    await act(async () => { result.current.task.refresh(); });
    await waitFor(() => expect(result.current.trace.connection).toBe("history"));
    vi.mocked(api.getAgentTask).mockResolvedValue(task({ status: "running" }));
    await act(async () => { result.current.task.refresh(); });
    await waitFor(() => expect(result.current.trace.rows).toHaveLength(3));
    expect(cursors).toEqual([0, 1]);
    expect(result.current.trace.rows[2]).toMatchObject({ text: "从检查点继续" });
  });

  it("loads rejected findings, shows measured coverage, and persists a human disposition", async () => {
    const confirmed = finding({ verification_tier: "tier_c_static", critic_verdict: "accepted" });
    const rejected = finding({ id: "fp", title: "已检查的信号", critic_verdict: "rejected_fp", critic_confidence: 0, critic_reasoning: "已有校验", counter_evidence: [{ check: "validator" }] });
    vi.mocked(api.getAgentFindings).mockResolvedValue([confirmed, rejected]);
    renderTask();
    expect(await screen.findByRole("tab", { name: "Trace en direct" })).toHaveAttribute("aria-selected", "true");
    await userEvent.click(screen.getByRole("tab", { name: "Constats et chaînes de preuves" }));
    expect(await screen.findByText("校验缺失")).toBeVisible();
    expect(api.getAgentFindings).toHaveBeenCalledWith("task", { include_rejected: true, skip: 0, limit: 200 });
    expect(screen.getByRole("meter", { name: "Couverture des tranches" })).toHaveAttribute("aria-valuenow", "75");
    expect(screen.getByText("Taux d'utilisation du cache de prompts 25%")).toBeVisible();
    expect(screen.getByLabelText("Phase d'audit").children).toHaveLength(6);
    await userEvent.click(screen.getByRole("button", { name: /Faux positifs rejetés par le Critic.*1/ }));
    expect(screen.getByText("已有校验")).toBeVisible();
    expect(screen.getByText("0%")).toBeVisible();
    expect(screen.getByText("validator")).toBeVisible();
    vi.mocked(api.updateAgentFinding).mockResolvedValue(finding({ id: "fp", status: "false_positive" }));
    vi.mocked(api.getAgentFindings).mockResolvedValue([confirmed, { ...rejected, status: "false_positive" }]);
    await userEvent.click(screen.getByRole("button", { name: "Marquer comme faux positif" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Marquer comme faux positif" })).toBeDisabled());
    expect(api.updateAgentFinding).toHaveBeenCalledWith("task", "fp", { status: "false_positive" });
    fireEvent.change(screen.getByRole("combobox", { name: "Gravité" }), { target: { value: "low" } });
    expect(screen.getByText("Aucun constat ne correspond à ces filtres")).toBeVisible();
  });

  it("combines finding type, keyword and manual status across the automated groups", async () => {
    const user = userEvent.setup();
    const accepted = finding({ verification_tier: "tier_c_static", critic_verdict: "accepted", file_path: "src/checks.ts" });
    vi.mocked(api.getAgentFindings).mockResolvedValue([
      { ...accepted, id: "amount", title: "Amount limit", file_path: "src/ledger.ts", cwe_id: "CWE-20",
        vulnerability_type: "Validation", description: "Decimal precision", status: "needs_review" },
      { ...accepted, id: "legacy", title: "Legacy input", vulnerability_type: "Validation", status: "open" },
      { ...accepted, id: "role", title: "Role check", vulnerability_type: "Access", status: "new" },
      finding({ id: "owner", title: "Owner check", vulnerability_type: "Access", status: "confirmed", file_path: "src/owner.ts" }),
    ]);
    renderTask();
    await user.click(await screen.findByRole("tab", { name: "Constats et chaînes de preuves" }));
    const type = screen.getByRole("combobox", { name: "Type de vulnérabilité" });
    const status = screen.getByRole("combobox", { name: "Statut de tri" });
    const severity = screen.getByRole("combobox", { name: "Gravité" });
    const search = screen.getByRole("searchbox");
    expect(within(type).getAllByRole("option").map(option => option.textContent)).toEqual(["Tous les types", "Access", "Validation"]);

    await user.selectOptions(type, "Validation");
    expect(screen.getByText("Legacy input")).toBeVisible();
    expect(screen.queryByText("Role check")).toBeNull();
    await user.selectOptions(status, "needs_review");
    expect(screen.getByText("Amount limit")).toBeVisible();
    expect(screen.queryByText("Legacy input")).toBeNull();
    expect(screen.getByRole("button", { name: /Constats à confiance élevée.*1/ })).toHaveAttribute("aria-pressed", "true");
    await user.selectOptions(severity, "high");
    await user.type(search, "cWe-99");
    expect(screen.getByText("Aucun constat ne correspond à ces filtres")).toBeVisible();

    await user.click(screen.getByRole("button", { name: "Effacer les filtres" }));
    expect(search).toHaveValue("");
    for (const select of [type, status, severity]) expect(select).toHaveValue("");
    expect(screen.queryByRole("button", { name: "Effacer les filtres" })).toBeNull();
    expect(screen.getAllByRole("article")).toHaveLength(3);
    for (const term of ["AMOUNT", "LEDGER", "  cWe-20  ", "precision"]) {
      fireEvent.change(search, { target: { value: term } });
      expect(screen.getAllByRole("article")).toHaveLength(1);
      expect(screen.getByText("Amount limit")).toBeVisible();
    }
    fireEvent.change(search, { target: { value: "vALIDation" } });
    expect(screen.getAllByRole("article")).toHaveLength(2);
    await user.clear(search);
    await user.selectOptions(status, "new");
    expect(screen.getAllByRole("article")).toHaveLength(2);
    expect(screen.getByText("Legacy input")).toBeVisible();
    expect(screen.getByText("Role check")).toBeVisible();
    await user.selectOptions(status, "confirmed");
    expect(screen.getByText("Owner check")).toBeVisible();
  });

  it("marks a finding as suspicious and displays the refreshed needs_review status", async () => {
    const user = userEvent.setup();
    const entry = finding();
    const updated = { ...entry, status: "needs_review" };
    vi.mocked(api.getAgentFindings).mockResolvedValue([entry]);
    renderTask();
    await user.click(await screen.findByRole("tab", { name: "Constats et chaînes de preuves" }));
    const status = screen.getByRole("combobox", { name: "Statut de tri" });
    await user.selectOptions(status, "new");
    vi.mocked(api.updateAgentFinding).mockResolvedValue(updated);
    vi.mocked(api.getAgentFindings).mockResolvedValue([updated]);
    await user.click(screen.getByRole("button", { name: "Suspect / À vérifier" }));
    expect(api.updateAgentFinding).toHaveBeenCalledWith(entry.task_id, entry.id, { status: "needs_review" });
    expect(await screen.findByText("Aucun constat ne correspond à ces filtres")).toBeVisible();
    await user.selectOptions(status, "needs_review");
    expect(screen.getByRole("button", { name: "Suspect / À vérifier" })).toBeDisabled();
    expect(screen.getByText("Tri manuel")).toHaveTextContent("Suspect / À vérifier");
  });

  it("links agents to slices and custom rules to recorded signal hits and findings", async () => {
    vi.mocked(api.getAgentSlices).mockResolvedValue([{
      id: "slice", task_id: "task", slice_key: "module", slice_type: "entrypoint_module", title: "校验模块",
      priority: "P0", target_files: ["src/input.ts"], entry_points: [], signal_ids: ["signal"], status: "skipped_budget",
      assigned_agent_id: "one", findings_count: 1, duration_ms: null,
    }]);
    vi.mocked(api.getAgentBlackboard).mockResolvedValue([{
      id: "note", task_id: "task", note_type: "custom_rule", note_key: "bounds", author_agent_id: "one",
      created_at: "2026-01-01T00:00:00Z", payload: { rule_id: "bounds" },
    }]);
    vi.mocked(api.getAgentSignals).mockResolvedValue([{
      id: "signal", task_id: "task", tool_name: "custom_rule", rule_id: "bounds", cwe_id: null, severity: "high",
      file_path: "src/input.ts", line_start: 1, line_end: 2, message: "输入范围", snippet: null,
      cluster_key: "input", triage_status: "confirmed", linked_finding_id: "finding",
    }]);
    renderTask();
    await userEvent.click(await screen.findByRole("tab", { name: "Tranches d'audit" }));
    expect(screen.getByText("Reste 1 tranches reportées faute de quota").closest("details")).toHaveAttribute("open");
    await userEvent.click(screen.getByRole("tab", { name: "Arbre d'exécution des agents" }));
    await userEvent.click(await screen.findByRole("button", { name: "校验模块" }));
    expect(screen.getByText("src/input.ts")).toBeVisible();
    expect(screen.getByText("Ignoré faute de budget")).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: "Agent one" }));
    expect(screen.getByRole("heading", { name: "Détails de l'agent" })).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: /Tranches attribuées.*校验模块/ }));
    expect(screen.getByLabelText("Filtrer par agent")).toHaveValue("");
    expect(screen.getByText("src/input.ts")).toBeVisible();
    await userEvent.click(screen.getByRole("tab", { name: "Surface d'attaque et tableau partagé" }));
    expect(screen.getByText("1 signaux liés")).toBeVisible();
    await userEvent.click(screen.getByText("1 signaux liés"));
    await userEvent.click(screen.getByRole("button", { name: /src\/input.ts:1-2.*输入范围/ }));
    expect(screen.getByRole("tab", { name: "Réserve de signaux SAST" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("button", { name: "Voir le constat lié" })).toBeVisible();
    await userEvent.click(screen.getByRole("tab", { name: "Surface d'attaque et tableau partagé" }));
    await userEvent.click(screen.getByRole("tab", { name: "Réserve de signaux SAST" }));
    fireEvent.change(screen.getByLabelText("Source du signal"), { target: { value: "bandit" } });
    expect(screen.getByText("Aucun signal ne correspond à ces filtres")).toBeVisible();
    fireEvent.change(screen.getByLabelText("Source du signal"), { target: { value: "custom_rule" } });
    await userEvent.click(screen.getByText("输入范围"));
    await userEvent.click(screen.getByRole("button", { name: "Voir le constat lié" }));
    expect(screen.getByText("校验缺失")).toBeVisible();
  });

  it("renders atomic calls in arrival order and opens the evidence matching a runtime candidate ID", async () => {
    const rejected = finding({ id: "database-id", candidate_id: "candidate", critic_verdict: "rejected_fp", title: "有边界检查", critic_reasoning: "先前已检查" });
    vi.mocked(api.getAgentFindings).mockResolvedValue([finding(), rejected]);
    vi.mocked(api.getAgentEvents).mockResolvedValue([
      recorded(1, "", { event_type: "tool_batch_start", agent_id: "one", payload: { count: 2 } }),
      recorded(2, "", { event_type: "tool_call", agent_id: "one", tool_name: "read", payload: { arguments: { path: "a.ts" }, call_id: "a" } }),
      recorded(3, "已记录", { event_type: "thinking", agent_id: "two", payload: { channel: "reasoning" } }),
      recorded(4, "", { event_type: "tool_call", agent_id: "one", tool_name: "list", payload: { call_id: "b" } }),
      recorded(5, "", { event_type: "tool_result", agent_id: "one", tool_name: "read", payload: { call_id: "a", duration_ms: 0, output: "file content" } }),
      recorded(6, "🔎 复核结果", { event_type: "finding_rejected_fp", payload: { artifact: { finding_id: "candidate", verdict: "rejected_fp", reasoning: "边界已验证" } } }),
      recorded(7, "submit_artifact", { event_type: "finding_new", finding_id: "finding" }),
    ]);
    renderTask();
    expect(await screen.findByText("复核结果")).toBeVisible();
    const entries = within(screen.getByLabelText("Trace d'exécution")).getAllByRole("listitem");
    const tags = ["TOOL", "THINK", "TOOL", "CRITIC", "VULN"];
    expect(entries).toHaveLength(tags.length);
    tags.forEach((tag, i) => expect(within(entries[i]).getByText(tag)).toBeVisible());
    expect(within(entries[1]).getByText("已记录")).toBeVisible();
    expect(within(entries[0]).getByText("Done")).toBeVisible();
    expect(within(entries[0]).getByText("0 ms")).toBeVisible();
    await userEvent.click(within(entries[0]).getByRole("button", { name: "Développer read" }));
    expect(within(entries[0]).getByText("file content")).toBeVisible();
    expect(within(entries[0]).getByText("Input")).toBeVisible();
    expect(within(entries[2]).getByText("Running")).toBeVisible();
    expect(within(entries[4]).getByText("校验缺失")).toBeVisible();
    expect(within(entries[4]).getByText("high")).toBeVisible();
    await userEvent.click(within(entries[3]).getByRole("button", { name: "Développer 复核结果" }));
    expect(within(entries[3]).getByText("边界已验证")).toBeVisible();
    await userEvent.click(within(entries[3]).getByRole("button", { name: "Voir la chaîne de preuves" }));
    expect(screen.getByRole("tab", { name: "Constats et chaînes de preuves" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("button", { name: /Faux positifs rejetés par le Critic/ })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText("先前已检查")).toBeVisible();
  });

  it("groups budget-skipped slices and reveals the linked slice even inside that group", async () => {
    const base: api.AuditSlice = { id: "slice", task_id: "task", slice_key: "other", slice_type: "module", title: "跳过模块", priority: "P0",
      target_files: ["other.ts"], entry_points: [], signal_ids: [], status: "skipped_budget", assigned_agent_id: "one", findings_count: 0, duration_ms: null };
    vi.mocked(api.getAgentSlices).mockResolvedValue([base, { ...base, id: "done", status: "completed", title: "已完成的模块" },
      { ...base, id: "live", status: "running", title: "执行中的模块", priority: "P1" }]);
    renderTask();
    await userEvent.click(await screen.findByRole("tab", { name: "Tranches d'audit" }));
    const skipped = screen.getByText("Reste 1 tranches reportées faute de quota").closest("details");
    expect(skipped).not.toHaveAttribute("open");
    expect(screen.getByText("执行中的模块").compareDocumentPosition(screen.getByText("已完成的模块")) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    await userEvent.click(screen.getByRole("tab", { name: "Arbre d'exécution des agents" }));
    await userEvent.click(screen.getByRole("button", { name: "跳过模块" }));
    const selectedSlice = screen.getByText("跳过模块").closest("details")!;
    expect(selectedSlice.parentElement?.closest("details")).toHaveAttribute("open");
    expect(within(selectedSlice).getByText("other.ts")).toBeVisible();
  });

  it("pauses auto-scroll and opens earlier server logs, including a short final page with sequence gaps", async () => {
    vi.mocked(api.getAgentEvents).mockResolvedValue(Array.from({ length: 125 }, (_, i) => recorded(i + 50, `日志 ${i + 50}`)));
    let deliver!: (page: api.AgentEvent[]) => void;
    vi.mocked(api.listAgentEvents).mockRejectedValueOnce(new Error("offline"))
      .mockImplementationOnce(() => new Promise(resolve => { deliver = resolve; }));
    renderTask();
    const load = await screen.findByRole("button", { name: "Charger les journaux serveur antérieurs" });
    await userEvent.click(load);
    expect(await screen.findByRole("alert")).toHaveTextContent("Impossible de charger les journaux serveur antérieurs");
    await userEvent.click(load);
    expect(load).toBeDisabled();
    expect(api.listAgentEvents).toHaveBeenLastCalledWith("task", { before_sequence: 50, limit: 500 }, expect.any(AbortSignal));
    expect(screen.getByRole("button", { name: "Défilement auto" })).toHaveAttribute("aria-pressed", "false");
    await act(async () => deliver([recorded(3, "最早的日志"), recorded(25, "另一条旧日志")]));
    expect(await screen.findByText("最早的日志")).toBeVisible();
    expect(screen.getByText("另一条旧日志")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Charger les journaux serveur antérieurs" })).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.queryByText("日志 174")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Afficher les enregistrements suivants" }));
    expect(screen.getByText("日志 174")).toBeVisible();
  });

  it("keeps the requested page boundary when live events arrive during a backwards read", async () => {
    const history = Array.from({ length: MAX_TRACE_ROWS + 1 }, (_, i) => recorded(i + 1, String(i + 1)));
    vi.mocked(api.getAgentTask).mockResolvedValue(task({ status: "running" }));
    vi.mocked(api.getAgentEvents).mockImplementation(async (_, params) => {
      const after = params?.after_sequence ?? 0;
      return history.slice(after, after + 500);
    });
    let send!: () => void;
    const live = new Promise<void>(resolve => { send = resolve; });
    vi.mocked(api.streamAgentEvents).mockImplementation(async function* (_id, _after, signal, onOpen) {
      onOpen?.();
      await live;
      yield recorded(history.length + 1, "live");
      await new Promise(resolve => signal?.addEventListener("abort", resolve, { once: true }));
    });
    let deliver!: (page: api.AgentEvent[]) => void;
    vi.mocked(api.listAgentEvents).mockImplementation(() => new Promise(resolve => { deliver = resolve; }));
    const { result } = renderHook(() => useAgentAuditState("task"));
    await waitFor(() => expect(result.current.trace.connection).toBe("live"));
    let request!: Promise<boolean>;
    act(() => { request = result.current.trace.loadEarlier(); });
    expect(api.listAgentEvents).toHaveBeenCalledWith("task", { before_sequence: 2, limit: 500 }, expect.any(AbortSignal));
    send();
    await waitFor(() => expect(result.current.trace.journal.getSnapshot().sequence).toBe(history.length + 1));
    await act(async () => { deliver(history.slice(0, 1)); await request; });
    expect(result.current.trace.rows.map(row => row.key)).toEqual([...history.map(event => event.id), String(history.length + 1)]);
    expect(result.current.trace.hasEarlierHistory).toBe(false);
  });

  it("shows live text and replaces it with its durable result while auto-scroll is paused", async () => {
    vi.mocked(api.getAgentTask).mockResolvedValue(task({ status: "running", completed_at: null, current_phase: "hunting" }));
    let finish!: () => void;
    const finalTurn = new Promise<void>(resolve => { finish = resolve; });
    vi.mocked(api.streamAgentEvents).mockImplementation(async function* (_id, _after, _signal, onOpen) {
      onOpen?.();
      yield recorded(1, "正在检查", { event_type: "thinking_delta", agent_id: "one" });
      await finalTurn;
      yield recorded(2, "已检查边界", { event_type: "thinking", agent_id: "one", payload: { channel: "thinking" } });
      yield { sequence: 3, event_type: "task_end", status: "completed" };
    });
    renderTask();
    expect(await screen.findByText("Connecté")).toBeVisible();
    expect(await screen.findByText("正在检查")).toBeVisible();
    expect(screen.getByLabelText("Diffusion en cours")).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: "Défilement auto" }));
    await userEvent.click(screen.getByRole("button", { name: "Filtrer par agent Review Agent" }));
    expect(screen.getByLabelText("Filtrer par agent")).toHaveValue("one");
    vi.mocked(api.getAgentTask).mockResolvedValue(task());
    finish();
    expect(await screen.findByText("已检查边界")).toBeVisible();
    expect(screen.queryByLabelText("Diffusion en cours")).toBeNull();
    expect(screen.queryByText("正在检查")).toBeNull();
    expect(screen.getAllByText("OUTPUT")).toHaveLength(1);
    expect(screen.getByRole("button", { name: "Défilement auto" })).toHaveAttribute("aria-pressed", "false");
    await userEvent.click(screen.getByRole("button", { name: "Voir les vulnérabilités et les chaînes de preuves par gravité" }));
    expect(screen.getByText("校验缺失")).toBeVisible();
  });

  it("stops reconnecting after the live stream expires", async () => {
    vi.mocked(api.getAgentTask).mockResolvedValue(task({ status: "running" }));
    vi.mocked(api.streamAgentEvents).mockImplementation(async function* () { throw new SessionExpiredError("expired"); });
    const { result } = renderHook(() => useAgentAuditState("task"));
    await waitFor(() => expect(result.current.trace.connection).toBe("error"));
    expect(result.current.trace.error).toBe("expired");
    expect(api.streamAgentEvents).toHaveBeenCalledOnce();
  });

  it("keeps Findings mounted without rendering it again when trace tokens arrive", async () => {
    vi.mocked(api.getAgentTask).mockResolvedValue(task({ status: "running" }));
    let send!: () => void;
    const release = new Promise<void>(resolve => { send = resolve; });
    vi.mocked(api.streamAgentEvents).mockImplementation(async function* (_id, _after, signal, onOpen) {
      onOpen?.();
      await release;
      yield { type: "thinking_delta", message: "one" };
      yield { type: "thinking_delta", message: " two" };
      await new Promise(resolve => signal?.addEventListener("abort", resolve, { once: true }));
    });
    const panel = vi.spyOn(await import("../components/FindingsPanel"), "FindingsPanel");
    try {
      renderTask();
      await screen.findByText("Connecté");
      await userEvent.click(screen.getByRole("tab", { name: "Constats et chaînes de preuves" }));
      expect(await screen.findByText("校验缺失")).toBeVisible();
      expect(panel).toHaveBeenCalled();
      const renders = panel.mock.calls.length;
      send();
      await screen.findByText(`1 ${i18n.t("agent:records")}`);
      expect(panel).toHaveBeenCalledTimes(renders);
      await userEvent.click(screen.getByRole("tab", { name: "Trace en direct" }));
      expect(screen.getByText("one two")).toBeVisible();
    } finally {
      panel.mockRestore();
    }
  });

  it("reconnects a silent stream from the last durable event", async () => {
    vi.useFakeTimers();
    const transport = await vi.importActual<typeof api>("@/shared/api/agentTasks");
    vi.mocked(api.getAgentTask).mockResolvedValue(task({ status: "running" }));
    vi.mocked(api.streamAgentEvents).mockImplementation(transport.streamAgentEvents);
    const stalled = new ReadableStream<Uint8Array>({
      start(controller) { controller.enqueue(new TextEncoder().encode('data: {"sequence":1,"type":"info","message":"saved"}\n\n')); },
    });
    const fetch = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(new Response(stalled))
      .mockResolvedValueOnce(new Response('data: {"sequence":2,"type":"task_end"}\n\n'));
    try {
      const { result } = renderHook(() => useAgentAuditState("task"));
      await act(async () => { await vi.advanceTimersByTimeAsync(0); });
      expect(result.current.trace.connection).toBe("live");
      await act(async () => { await vi.advanceTimersByTimeAsync(transport.SSE_IDLE_TIMEOUT_MS); });
      expect(result.current.trace.connection).toBe("retrying");
      expect(fetch.mock.calls[0][1]?.signal?.aborted).toBe(true);
      await act(async () => { await vi.advanceTimersByTimeAsync(1000); });
      expect(result.current.trace.connection).toBe("history");
      expect(fetch.mock.calls[1][0]).toBe("/api/v1/agent-tasks/task/events?after_sequence=1");
      expect(result.current.trace.rows).toMatchObject([{ text: "saved" }, { eventType: "task_end" }]);
    } finally {
      fetch.mockRestore();
      vi.useRealTimers();
    }
  });

  it("recovers missing sequences from history, resumes at the cursor, and applies the final snapshot", async () => {
    vi.mocked(api.getAgentTask).mockResolvedValueOnce(task({ status: "running", current_phase: "hunting", completed_at: null }))
      .mockResolvedValue(task());
    vi.mocked(api.getAgentEvents).mockResolvedValueOnce([recorded(1, "历史开始")])
      .mockResolvedValueOnce([recorded(2, "补回中间记录"), recorded(3, "实时记录")]).mockResolvedValue([]);
    vi.mocked(api.streamAgentEvents).mockImplementation(async function* (_id, _after, _signal, onOpen) {
      onOpen?.();
      yield recorded(3, "实时记录");
      yield { sequence: 4, type: "task_end", status: "completed" };
    });
    renderTask();
    expect(await screen.findByRole("tab", { name: "Trace en direct" })).toHaveAttribute("aria-selected", "true");
    expect(await screen.findByText("补回中间记录")).toBeVisible();
    expect(screen.getAllByText("实时记录")).toHaveLength(1);
    expect(api.getAgentEvents).toHaveBeenCalledWith("task", { after_sequence: 1, limit: 500 });
    expect(api.streamAgentEvents).toHaveBeenCalledWith("task", 1, expect.any(AbortSignal), expect.any(Function));
    expect(await screen.findByText("Relecture de l'historique")).toBeVisible();
    expect((await screen.findAllByText("Terminé"))[0]).toBeVisible();
  });

  it("discards a live delta whose durable result was already applied during gap backfill", async () => {
    vi.mocked(api.getAgentTask).mockResolvedValue(task({ status: "running" }));
    vi.mocked(api.getAgentEvents).mockResolvedValueOnce([recorded(1, "start")])
      .mockResolvedValueOnce([recorded(5, "final text", { event_type: "thinking", agent_id: "one" })]);
    vi.mocked(api.streamAgentEvents).mockImplementation(async function* () {
      yield recorded(4, "stale token", { event_type: "thinking_delta", agent_id: "one" });
      yield { sequence: 5, type: "task_end" };
    });
    const { result } = renderHook(() => useAgentAuditState("task"));
    await waitFor(() => expect(result.current.trace.connection).toBe("history"));
    expect(api.getAgentEvents).toHaveBeenCalledWith("task", { after_sequence: 1, limit: 500 });
    expect(result.current.trace.rows).toMatchObject([{ text: "start" }, { text: "final text", streaming: false }]);
  });

  it("advances the durable cursor when the last backfilled record is itself a delta", async () => {
    const token = recorded(3, "once", { event_type: "reasoning_delta", agent_id: "one" });
    vi.mocked(api.getAgentTask).mockResolvedValue(task({ status: "running" }));
    vi.mocked(api.getAgentEvents).mockResolvedValueOnce([recorded(1, "start")]).mockResolvedValueOnce([token]);
    vi.mocked(api.streamAgentEvents).mockImplementation(async function* () {
      yield token;
      yield { sequence: 3, type: "task_end" };
    });
    const { result } = renderHook(() => useAgentAuditState("task"));
    await waitFor(() => expect(result.current.trace.connection).toBe("history"));
    expect(result.current.trace.rows).toMatchObject([{ text: "start" }, { text: "once" }]);
  });
});
