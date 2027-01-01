import { createEvent, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { Toaster } from "sonner";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import PlanningLink from "@/components/layout/PlanningLink";
import { dayKey, hour, repeatText } from "@/components/planning/shared";
import i18n from "@/i18n";
import { api } from "@/shared/api/database";
import type { CalendarEvent, Schedule } from "@/shared/api/schedules";
import { apiClient } from "@/shared/api/serverClient";
import type { Project } from "@/shared/types";
import { getProjectCapabilities } from "@/shared/utils/permissions";
import { ProjectPlanningTab } from "../project-detail/components/ProjectPlanningTab";
import Planning from "../Planning";

vi.mock("@/shared/context/AuthContext", () => ({ useAuth: () => ({ user: { id: "me", role: "member" } }) }));

const NAME = "Portail des virements internationaux";
const project = { id: "p", name: NAME, owner_id: "me", source_type: "zip", is_active: true } as Project;
const at = (day: number, time = "22:00") => new Date(`2030-03-${String(day).padStart(2, "0")}T${time}:00`).toISOString();
const event = (values: Partial<CalendarEvent>): CalendarEvent => ({
  id: "e", kind: "audit", state: "planned", at: at(12), end: null, by: "Walid", project_id: "p", project_name: NAME, schedule_id: "s",
  run_id: null, link: null, reason: null, findings: null, critical: null, repeat: "none", verification_level: "analysis_only", can_edit: true, counts: null, ...values,
});
const schedule: Schedule = {
  id: "s", project_id: "p", project_name: NAME, name: null, kind: "audit", start_date: "2030-03-12", time: "22:00", timezone: "UTC", repeat: "none", weekdays: [],
  options: { verification_level: "analysis_only" }, enabled: true, stop_reason: null, next_run_at: at(12), created_by: "Walid", can_edit: true,
};
let events: CalendarEvent[];

beforeEach(async () => {
  await i18n.changeLanguage("fr");
  localStorage.clear();
  vi.useFakeTimers({ now: new Date("2030-03-05T10:00:00"), toFake: ["Date"] });
  events = [];
  vi.spyOn(api, "getAllProjects").mockResolvedValue([project]);
  vi.spyOn(apiClient, "get").mockImplementation(async path => ({
    data: path === "/schedules/calendar" ? events : path === "/schedules/badge" ? { today: 2, problem_at: "2030-03-05T08:00:00Z" } : [schedule],
  }));
});
afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks(); });

function Where() { return <p data-testid="where">{useLocation().pathname}</p>; }
function show() {
  render(<MemoryRouter initialEntries={["/planning"]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
    <Routes><Route path="/planning" element={<Planning />} /><Route path="*" element={<Where />} /></Routes><Toaster /></MemoryRouter>);
  return userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
}
const chip = (name: RegExp) => screen.findByRole("button", { name });
const cell = (day: number) => screen.getByRole("button", { name: new RegExp(`(Planifier le )?\\S+ ${day} mars$`) }).closest("[role=gridcell]")!;

function drag(source: HTMLElement, target: Element) {
  const dataTransfer = { setData: vi.fn(), getData: vi.fn(), effectAllowed: "", dropEffect: "" };
  fireEvent.dragStart(source, { dataTransfer });
  const over = createEvent.dragOver(target, { dataTransfer });
  fireEvent(target, over);
  fireEvent.drop(target, { dataTransfer });
  return over.defaultPrevented;
}

it("shows the whole month, one card per day, with past and future audits", async () => {
  events = [
    event({ id: "old", state: "completed", at: at(2, "09:00"), end: at(2, "10:40"), link: "/agent-audit/old", findings: 12, critical: 2, schedule_id: null, verification_level: "analysis_only" }),
    event({}),
  ];
  const user = show();
  expect(screen.getByRole("heading", { name: "mars 2030" })).toBeVisible();
  expect(screen.getAllByRole("gridcell")).toHaveLength(35);
  const done = await chip(/^9h, Portail/);
  expect(done).toHaveTextContent(`9h :${NAME}`);
  await user.hover(done);
  expect(screen.getByRole("tooltip")).toHaveTextContent(`${NAME}Audit complet, sans attaque, terminé en 1 h 40 min12 failles, dont 2 critiques`);
  await user.unhover(done);
  expect(screen.queryByRole("tooltip")).toBeNull();
  await user.hover(await chip(/^22h, .*prévu$/));
  expect(screen.getByRole("tooltip")).toHaveTextContent(`${NAME}Audit complet, sans attaquePrévu à 22h, par Walid`);
  await user.click(done);
  expect(screen.getByTestId("where")).toHaveTextContent("/agent-audit/old");
});

it("plans an audit from a day, with the date already filled and the sandbox choice", async () => {
  const post = vi.spyOn(apiClient, "post").mockResolvedValue({ data: schedule });
  const user = show();
  await waitFor(() => expect(screen.getByRole("button", { name: "Planifier un audit" })).toBeVisible());
  expect(screen.getByRole("button", { name: /^lundi 4 mars$/ })).toBeDisabled();
  await user.click(screen.getByRole("button", { name: "Planifier le mardi 12 mars" }));
  const form = within(screen.getByRole("dialog"));
  expect(form.getByLabelText("Date")).toHaveValue("2030-03-12");
  await user.selectOptions(form.getByLabelText("Essai des attaques"), "no_sandbox");
  await user.selectOptions(form.getByLabelText("Répéter"), "weekly");
  await user.click(form.getByRole("button", { name: "vendredi" }));
  await user.click(form.getByRole("button", { name: "Planifier" }));
  await waitFor(() => expect(post).toHaveBeenCalledWith("/schedules/", expect.objectContaining({
    project_id: "p", kind: "audit", start_date: "2030-03-12", time: "22:00", repeat: "weekly", weekdays: [1, 4], options: { verification_level: "no_sandbox" },
  })));
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("refuses a past hour and shows the reason given by the server", async () => {
  const post = vi.spyOn(apiClient, "post").mockRejectedValue({ response: { data: { detail: "Ce projet a déjà 50 plannings actifs." } } });
  const user = show();
  await user.click(await screen.findByRole("button", { name: "Planifier un audit" }));
  const form = within(screen.getByRole("dialog"));
  fireEvent.change(form.getByLabelText("Heure"), { target: { value: "09:00" } });
  await user.click(form.getByRole("button", { name: "Planifier" }));
  expect(form.getByRole("alert")).toHaveTextContent("à venir");
  expect(post).not.toHaveBeenCalled();
  fireEvent.change(form.getByLabelText("Heure"), { target: { value: "23:00" } });
  await user.click(form.getByRole("button", { name: "Planifier" }));
  expect(await form.findByRole("alert")).toHaveTextContent("50 plannings");
});

it("moves a planned audit by dragging it, and can undo", async () => {
  events = [event({})];
  const put = vi.spyOn(apiClient, "put").mockResolvedValue({ data: { ...schedule, next_run_at: at(14) } });
  const user = show();
  const source = await chip(/^22h/);
  expect(drag(source, cell(4))).toBe(false);  // dans le passé
  expect(drag(source, cell(14))).toBe(true);
  await waitFor(() => expect(put).toHaveBeenCalledWith("/schedules/s/move", { at: at(12), to_date: "2030-03-14", scope: "all" }));
  expect(put).toHaveBeenCalledTimes(1);
  await user.click(await screen.findByRole("button", { name: "Annuler" }));
  await waitFor(() => expect(put).toHaveBeenLastCalledWith("/schedules/s/move", { at: at(14), to_date: "2030-03-12", scope: "all" }));
});

it("asks what to move when the audit repeats, and undoes one date", async () => {
  events = [event({ repeat: "weekly" })];
  const put = vi.spyOn(apiClient, "put").mockResolvedValue({ data: { ...schedule, id: "single", next_run_at: at(14) } });
  const user = show();
  drag(await chip(/^22h/), cell(14));
  await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Seulement celui-ci" }));
  expect(put).toHaveBeenCalledWith("/schedules/s/move", { at: at(12), to_date: "2030-03-14", scope: "one" });
  await user.click(await screen.findByRole("button", { name: "Annuler" }));
  await waitFor(() => expect(put).toHaveBeenLastCalledWith("/schedules/s/restore", { day: "2030-03-12", moved_id: "single" }));
});

it("never lets a finished audit or someone else's audit be moved", async () => {
  events = [event({ id: "a", can_edit: false }), event({ id: "b", state: "completed", at: at(3), link: "/agent-audit/b" })];
  show();
  expect(await chip(/prévu$/)).toHaveAttribute("draggable", "false");
  expect(await chip(/terminé$/)).toHaveAttribute("draggable", "false");
});

it("shows three audits then the rest, and the whole day on click", async () => {
  events = [1, 2, 3, 4, 5, 6, 7].map(index => event({ id: `e${index}`, at: at(12, `0${index}:00`) }));
  const user = show();
  await user.click(await screen.findByRole("button", { name: "+4" }));
  expect(within(screen.getByRole("dialog")).getAllByRole("listitem")).toHaveLength(7);
});

it("explains a missed audit and launches it", async () => {
  events = [event({ state: "missed", at: at(3), schedule_id: null, run_id: "r", reason: "Le serveur était éteint à l'heure prévue" })];
  const put = vi.spyOn(apiClient, "put").mockResolvedValue({ data: {} });
  const user = show();
  await user.click(await chip(/manqué$/));
  const dialog = within(screen.getByRole("dialog"));
  expect(dialog.getByText(/serveur était éteint/)).toBeVisible();
  await user.click(dialog.getByRole("button", { name: "Lancer maintenant" }));
  await waitFor(() => expect(put).toHaveBeenCalledWith("/schedules/runs/r/launch"));
});

it("removes one date or the whole series", async () => {
  events = [event({ repeat: "daily" })];
  const remove = vi.spyOn(apiClient, "delete").mockResolvedValue({ data: {} });
  const user = show();
  await user.click(await chip(/^22h/));
  await user.click(screen.getByRole("button", { name: "Supprimer" }));
  expect(screen.getByRole("button", { name: "Supprimer toute la série" })).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Seulement celui-ci" }));
  expect(remove).toHaveBeenCalledWith("/schedules/s", { params: { at: at(12) } });
});

it("edits with the saved choices", async () => {
  events = [event({})];
  const patch = vi.spyOn(apiClient, "patch").mockResolvedValue({ data: schedule });
  const user = show();
  await user.click(await chip(/^22h/));
  await user.click(screen.getByRole("button", { name: "Modifier" }));
  const date = await screen.findByLabelText("Date");
  expect(screen.getByLabelText("Essai des attaques")).toHaveValue("analysis_only");
  fireEvent.change(date, { target: { value: "2030-03-20" } });
  await user.click(screen.getByRole("button", { name: "Enregistrer" }));
  await waitFor(() => expect(patch).toHaveBeenCalledWith("/schedules/s", expect.objectContaining({ start_date: "2030-03-20", time: "22:00" })));
});

it("says when the calendar cannot be loaded and retries", async () => {
  vi.spyOn(apiClient, "get").mockRejectedValueOnce(new Error("réseau"));
  const user = show();
  expect(await screen.findByRole("alert")).toHaveTextContent("n'a pas pu être chargé");
  await user.click(screen.getByRole("button", { name: "Réessayer" }));
  await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
});

it("shows the count and a red dot in the top bar until the calendar is opened", async () => {
  const icon = (path: string) => render(<MemoryRouter initialEntries={[path]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}><PlanningLink /></MemoryRouter>);
  const first = icon("/dashboard");
  expect(await screen.findByRole("link", { name: "Planning, 2 aujourd'hui, un audit n'a pas abouti" })).toHaveAttribute("href", "/planning");
  expect(screen.getByTestId("planning-problem")).toBeInTheDocument();
  first.unmount();
  localStorage.setItem("deepaudit_planning_seen", "2030-03-05T09:00:00Z");
  icon("/dashboard");
  expect(await screen.findByRole("link", { name: "Planning, 2 aujourd'hui" })).toBeVisible();
});

it("lists the planned audits in the project, with pause and read-only mode", async () => {
  const post = vi.spyOn(apiClient, "post").mockResolvedValue({ data: schedule });
  const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
  const caps = getProjectCapabilities(project, { id: "me", role: "member" });
  const view = (can_scan: boolean) => <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}><ProjectPlanningTab project={project} caps={{ ...caps, can_scan }} /></MemoryRouter>;
  const { unmount } = render(view(true));
  const row = (await screen.findByText("mardi 12 mars")).closest("tr")!;
  expect(row).toHaveTextContent("22h, par Walid");
  await user.click(within(row).getByRole("button", { name: "Mettre en pause" }));
  expect(post).toHaveBeenCalledWith("/schedules/s/pause");
  unmount();
  vi.spyOn(apiClient, "get").mockResolvedValue({ data: [{ ...schedule, can_edit: false, enabled: false, next_run_at: null, stop_reason: "Le projet n'est plus actif" }] });
  render(view(false));
  expect(await screen.findByText("Le projet n'est plus actif")).toBeVisible();
  expect(screen.queryByRole("button")).toBeNull();
});

it("writes hours and repetitions in plain words", async () => {
  const t = i18n.t.bind(i18n) as never;
  expect(hour(new Date(2030, 2, 5, 9, 5))).toBe("9h05");
  expect(dayKey(new Date(2030, 2, 5, 0, 30))).toBe("2030-03-05");
  expect(repeatText({ repeat: "weekly", weekdays: [0, 3], start_date: "2030-03-05" }, t)).toBe("chaque semaine : lundi, jeudi");
  expect(repeatText({ repeat: "monthly", weekdays: [], start_date: "2030-03-31" }, t)).toBe("chaque mois, le 31");
  await i18n.changeLanguage("en");
  expect(hour(new Date(2030, 2, 5, 9, 5))).toBe("9:05");
});
