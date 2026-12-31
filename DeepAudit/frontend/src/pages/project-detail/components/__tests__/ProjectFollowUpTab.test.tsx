import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import i18n, { resources } from "@/i18n";
import type { AgentTask } from "@/shared/api/agentTasks";
import type { FixReview, FixReviewItem } from "@/shared/api/fixReviews";
import { apiClient } from "@/shared/api/serverClient";
import type { Project } from "@/shared/types";
import { getProjectCapabilities } from "@/shared/utils/permissions";
import { POLL_MS, ProjectFollowUpTab } from "../ProjectFollowUpTab";

const project = { id: "p", name: "Boutique", source_type: "zip", owner_id: "o", default_branch: "main" } as Project;
const audit = { id: "v1", status: "completed", created_at: "2026-12-01T10:00:00Z", findings_count: 8, audit_scope: null } as AgentTask;
const caps = getProjectCapabilities({ ...project, current_user_role: "owner" } as Project, { id: "o", role: "member" } as never);
const viewer = { ...caps, can_scan: false, can_triage: false, can_manage_source: false };

const item = (values: Partial<FixReviewItem>): FixReviewItem => ({
  id: "i", status: "done", error_message: null, title: "Injection SQL", severity: "critical", file: "depot.py", line: 9, code: "avant()", code_line: 9,
  description: null, suggestion: "Paramétrer", previous_verdict: null, verdict: "fixed", final_verdict: "fixed", method: "test", reasoning: "La valeur est liée.",
  evidence: [{ file: "depot.py", line: 10, code: "apres()" }], remaining: [], notes: ["second_check_agrees"], test_output: "lignes 0", regression: false,
  manual_verdict: null, manual_comment: null, manual_by: null, manual_at: null, ...values,
});
const items = [item({}), item({ id: "j", title: "Solde lisible", severity: "high", verdict: "still_present", final_verdict: "still_present", method: "reading",
  remaining: ["GET /comptes"], notes: ["partly_fixed"], regression: true, test_output: null })];
const base: FixReview = {
  id: "r2", project_id: "p", number: 2, base_task_id: "v1", base_review_id: null, branch_name: null, source_label: "boutique.zip", status: "completed", mode: "both",
  sandbox_scope: "high", token_budget: null, tokens_used: 1200, error_message: null, audit_task_id: "n", created_at: "2026-12-31T10:00:00Z", started_at: "2026-12-31T10:00:00Z",
  completed_at: "2026-12-31T11:00:00Z", counts: { total: 2, fixed: 1, still_present: 1, needs_review: 0, unchecked: 0, regressions: 1, new: 1 }, warnings: [],
  changes: { known: true, files_total: 12, modified: ["depot.py"], added: ["virement.py"], deleted: [], moved: [], routes_added: [{ label: "POST /virement", file: "virement.py" }], dependencies: [] },
  items, new_findings: [{ id: "f", task_id: "n", title: "Montant négatif", severity: "critical", file: "virement.py", line: 11, description: "Aucun contrôle.", code: "float(x)", suggestion: null, verified: true }],
  audit_status: "completed",
};
let current: FixReview | null;

beforeEach(async () => {
  await i18n.changeLanguage("fr");
  current = base;
  vi.spyOn(apiClient, "get").mockImplementation(async path => ({ data: path === "/fix-reviews/" ? (current ? [current] : []) : current }));
});
afterEach(() => { vi.restoreAllMocks(); vi.useRealTimers(); });

const open = (rights = caps, tasks = [audit]) => { render(<MemoryRouter><ProjectFollowUpTab project={project} caps={rights} agentTasks={tasks} /></MemoryRouter>); return userEvent.setup(); };

it("shows the four numbers, filters with them and opens a flaw", async () => {
  const user = open();
  expect(await screen.findByRole("button", { name: "1 Corrigées" })).toBeVisible();
  expect(screen.getByText("Réapparue")).toBeVisible();
  await user.click(screen.getByRole("button", { name: "1 Toujours là" }));
  expect(screen.queryByText("Injection SQL")).toBeNull();
  await user.click(screen.getByRole("button", { name: /Solde lisible/ }));
  expect(screen.getByText("GET /comptes")).toBeVisible();
  expect(screen.getByText(/au moins un chemin reste ouvert/)).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Tout afficher" }));
  await user.click(screen.getByRole("button", { name: /Injection SQL/ }));
  expect(screen.getByText("Attaque rejouée dans la sandbox")).toBeVisible();
  expect(screen.getByText("Confirmé par un deuxième agent.")).toBeVisible();
  await user.click(screen.getByRole("button", { name: /Montant négatif/ }));
  expect(screen.getByText("Aucun contrôle.")).toBeVisible();
  expect(screen.getByRole("link", { name: "Voir l'audit des nouveautés" })).toHaveAttribute("href", "/agent-audit/n");
});

it("requires a comment to change a status and keeps the AI's answer", async () => {
  const patch = vi.spyOn(apiClient, "patch").mockImplementation(async () => {
    current = { ...base, items: [items[0], { ...items[1], manual_verdict: "fixed", final_verdict: "fixed", manual_by: "Walid", manual_comment: "Pare-feu", manual_at: "2026-12-31" }] };
    return { data: {} };
  });
  const user = open();
  await user.click(await screen.findByRole("button", { name: /Solde lisible/ }));
  await user.click(screen.getByRole("button", { name: "Changer le statut" }));
  await user.selectOptions(screen.getByRole("combobox"), "fixed");
  await user.click(screen.getByRole("button", { name: "Enregistrer" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Écrivez un commentaire.");
  expect(patch).not.toHaveBeenCalled();
  await user.type(screen.getByRole("textbox"), "Pare-feu");
  await user.click(screen.getByRole("button", { name: "Enregistrer" }));
  expect(patch).toHaveBeenCalledWith("/fix-reviews/r2/items/j", { verdict: "fixed", comment: "Pare-feu" });
  expect(await screen.findByText("IA : Toujours là → Walid : Corrigée")).toBeVisible();
});

it("gives a read-only view to a viewer", async () => {
  const user = open(viewer);
  await user.click(await screen.findByRole("button", { name: /Solde lisible/ }));
  for (const name of ["Changer le statut", "Revérifier", "Vérifier les corrections", "Supprimer", "Reprendre"]) expect(screen.queryByRole("button", { name })).toBeNull();
  expect(screen.getByRole("button", { name: "PDF" })).toBeVisible();
});

it("starts a first review with the new ZIP, then launches it with the chosen options", async () => {
  current = null;
  const post = vi.spyOn(apiClient, "post").mockImplementation(async path => {
    if (path === "/projects/p/zip") return { data: { message: "ok" } };
    current = { ...base, status: path === "/fix-reviews/" ? "ready" : "running", started_at: path === "/fix-reviews/" ? null : base.started_at };
    return { data: current };
  });
  const user = open();
  await user.upload(await screen.findByLabelText("Nouvelle version", { selector: "input" }), new File(["x"], "v2.zip", { type: "application/zip" }));
  await user.click(screen.getByRole("button", { name: "Comparer les versions" }));
  expect(await screen.findByText(/POST \/virement/)).toBeVisible();
  expect(post.mock.calls.map(call => call[0])).toEqual(["/projects/p/zip", "/fix-reviews/"]);
  expect(post.mock.calls[1][1]).toEqual({ project_id: "p", base_task_id: "v1" });
  await user.click(screen.getByRole("radio", { name: "Les corrections seulement" }));
  await user.selectOptions(screen.getByLabelText("Rejouer les attaques dans la sandbox"), "all");
  await user.click(screen.getByRole("button", { name: "Lancer" }));
  expect(post).toHaveBeenLastCalledWith("/fix-reviews/r2/start", { mode: "fixes", sandbox_scope: "all" });
  expect(await screen.findByRole("button", { name: "Arrêter" })).toBeVisible();
});

it("explains a refused upload in plain words", async () => {
  current = null;
  vi.spyOn(console, "error").mockImplementation(() => undefined);
  vi.spyOn(apiClient, "post").mockRejectedValue({ response: { data: { detail: "La taille du fichier ne peut pas dépasser 500 Mo" } } });
  const user = open();
  await user.upload(await screen.findByLabelText("Nouvelle version", { selector: "input" }), new File(["x"], "v2.zip"));
  await user.click(screen.getByRole("button", { name: "Comparer les versions" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("500 Mo");
});

it("warns when nothing changed, when the project is wrong and when the base is unknown", async () => {
  current = { ...base, status: "ready", started_at: null, changes: { ...base.changes!, same_code: true } };
  const first = render(<MemoryRouter><ProjectFollowUpTab project={project} caps={caps} agentTasks={[audit]} /></MemoryRouter>);
  expect(await screen.findByText(/Rien n'a changé/)).toBeVisible();
  expect(screen.queryByRole("button", { name: "Lancer" })).toBeNull();
  const removed = vi.spyOn(apiClient, "delete").mockImplementation(async () => { current = null; return { data: {} }; });
  await userEvent.click(screen.getByRole("button", { name: "Envoyer la nouvelle version" }));
  expect(await screen.findByLabelText("Version de départ")).toBeVisible();
  expect(removed).toHaveBeenCalledWith("/fix-reviews/r2");
  first.unmount();
  current = { ...base, status: "ready", started_at: null, changes: { ...base.changes!, other_project: true } };
  const second = render(<MemoryRouter><ProjectFollowUpTab project={project} caps={caps} agentTasks={[audit]} /></MemoryRouter>);
  expect(await screen.findByText(/est-ce le bon projet/)).toBeVisible();
  second.unmount();
  current = { ...current, changes: { known: false, files_total: 12 } };
  open();
  expect(await screen.findByLabelText("Redonner le ZIP de la version de départ")).toBeVisible();
  expect(screen.getByRole("radio", { name: "Les corrections et les nouveautés" })).toBeDisabled();
  expect(screen.getByRole("radio", { name: "Les corrections seulement" })).toBeChecked();
});

it("refreshes while running and stops when it is over", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  current = { ...base, status: "running", items: [items[0], { ...items[1], status: "running", verdict: null, final_verdict: null }], counts: { ...base.counts, unchecked: 1 } };
  open();
  expect(await screen.findByText("Failles vérifiées : 1 sur 2")).toBeVisible();
  current = base;
  await act(async () => { await vi.advanceTimersByTimeAsync(POLL_MS + 10); });
  await waitFor(() => expect(screen.queryByRole("button", { name: "Arrêter" })).toBeNull());
  expect(await screen.findByRole("button", { name: "Vérifier les corrections" })).toBeVisible();
  const calls = vi.mocked(apiClient.get).mock.calls.length;
  await act(async () => { await vi.advanceTimersByTimeAsync(POLL_MS * 3); });
  expect(vi.mocked(apiClient.get).mock.calls.length).toBe(calls);
});

it("keeps results and offers to resume after a failure", async () => {
  current = { ...base, status: "failed", error_message: "IA indisponible", warnings: ["sandbox_unavailable"], counts: { ...base.counts, unchecked: 1 },
    items: [items[0], { ...items[1], status: "pending", verdict: null, final_verdict: null }] };
  const post = vi.spyOn(apiClient, "post").mockResolvedValue({ data: base });
  const user = open();
  expect(await screen.findByText("IA indisponible")).toBeVisible();
  expect(screen.getByText(/les attaques n'ont pas été rejouées/)).toBeVisible();
  expect(screen.getByText("En attente")).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Reprendre" }));
  expect(post).toHaveBeenCalledWith("/fix-reviews/r2/resume", {});
});

it("explains what is missing before the first follow-up and when loading fails", async () => {
  current = null;
  const first = render(<MemoryRouter><ProjectFollowUpTab project={project} caps={caps} agentTasks={[]} /></MemoryRouter>);
  expect(await screen.findByText("Il faut d'abord un audit par agents terminé.")).toBeVisible();
  first.unmount();
  vi.mocked(apiClient.get).mockRejectedValue(new Error("réseau"));
  open();
  expect(await screen.findByText("Impossible de charger le suivi")).toBeVisible();
});

it("never offers the audit of new code as a starting version", async () => {
  current = null;
  open(caps, [audit, { ...audit, id: "child", audit_scope: { fix_review_id: "r2" } } as AgentTask]);
  const choice = await screen.findByLabelText("Version de départ");
  expect(within(choice).getAllByRole("option")).toHaveLength(1);
});

it("has words for every note and warning the server can send", async () => {
  const { readFileSync } = await import("node:fs");
  const source = readFileSync("../backend/app/services/fix_tracking/report.py", "utf8");
  const codes = (name: string) => [...source.split(`${name} = {`)[1].split("\n}")[0].matchAll(/^ {4}"(\w+)":/gm)].map(match => match[1]);
  const words = resources.fr.followUp as Record<string, string>;
  expect(codes("NOTES").length).toBeGreaterThan(10);
  for (const code of codes("NOTES")) expect(words[`note_${code}`], code).toBeTruthy();
  for (const code of codes("WARNINGS")) expect(words[`warn_${code}`], code).toBeTruthy();
});
