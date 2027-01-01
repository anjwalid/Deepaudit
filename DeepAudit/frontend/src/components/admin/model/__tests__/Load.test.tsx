import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import i18n from "@/i18n";
import { QueueNotice } from "@/components/audit/QueueNotice";
import * as load from "@/shared/api/load";
import { LoadPanel } from "../LoadPanel";
import { QueuePanel } from "../QueuePanel";

const limits = { parallel_audits: 2, audits_per_person: 1, agents_per_audit: 6, scan_requests: 3, scan_gap_ms: 2000 };
const item = (id: string, more = {}): load.QueueItem => ({
  id, kind: "audit", work_id: id, project: `Project ${id}`, person: "Sam", queued_at: "2027-01-01T10:00:00Z", started_at: null, ...more,
});

beforeEach(async () => {
  await i18n.changeLanguage("en-US");
  vi.spyOn(load, "getLoad").mockResolvedValue({ ...limits, running: 0, waiting: 0, model_down_since: null });
  vi.spyOn(load, "updateLoad").mockImplementation(async next => ({ ...next, running: 0, waiting: 0, model_down_since: null }));
});
afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks(); });

it("shows what the limits mean for the model, and saves them", async () => {
  const user = userEvent.setup(), onChange = vi.fn();
  render(<LoadPanel onChange={onChange} />);
  const audits = await screen.findByLabelText("Audits at the same time");
  expect(screen.getByText(/2 audits × 6 agents = at most 12 model calls/)).toBeVisible();
  expect(screen.getByRole("button", { name: "Save changes" })).toBeDisabled();
  fireEvent.change(audits, { target: { value: "3" } });
  expect(screen.getByText(/at most 18 model calls/)).toBeVisible();
  fireEvent.change(screen.getByLabelText("Pause between requests (ms)"), { target: { value: "0" } });
  await user.click(screen.getByRole("checkbox", { name: "No limit" }));
  expect(screen.getByLabelText("Per person")).toBeDisabled();
  await user.click(screen.getByRole("button", { name: "Save changes" }));
  expect(load.updateLoad).toHaveBeenCalledWith({ ...limits, parallel_audits: 3, audits_per_person: null, scan_gap_ms: 0 });
  await waitFor(() => expect(onChange).toHaveBeenCalledOnce());
});

it("refuses an empty or out of range number", async () => {
  const user = userEvent.setup();
  render(<LoadPanel onChange={vi.fn()} />);
  const audits = await screen.findByLabelText("Audits at the same time");
  for (const value of ["", "0", "17"]) {
    fireEvent.change(audits, { target: { value } });
    await user.click(screen.getByRole("button", { name: "Save changes" }));
  }
  expect(load.updateLoad).not.toHaveBeenCalled();
});

it("lists the queue in order, says why it is stuck and moves an audit to the front", async () => {
  const queue: load.Queue = {
    items: [item("a", { started_at: "2027-01-01T10:05:00Z" }), item("b"), item("c", { kind: "planned" })],
    model_down_since: "2027-01-01T14:20:00Z", model_problem: "connection refused",
  };
  vi.spyOn(load, "getQueue").mockResolvedValue(queue);
  vi.spyOn(load, "moveFirst").mockResolvedValue({ ...queue, items: [queue.items[0], queue.items[2], queue.items[1]], model_down_since: null, model_problem: null });
  const user = userEvent.setup();
  render(<QueuePanel version={0} />);
  expect(await screen.findByRole("alert")).toHaveTextContent(/2 audits waiting.*connection refused/);
  const rows = () => screen.getAllByRole("listitem").map(row => row.textContent);
  expect(rows()[0]).toContain("Running");
  expect(rows()[2]).toMatch(/No\. 2.*Project c.*Scheduled audit/);
  expect(screen.getAllByRole("button", { name: "Move to front" })).toHaveLength(1);
  await user.click(within(screen.getAllByRole("listitem")[2]).getByRole("button"));
  expect(load.moveFirst).toHaveBeenCalledWith("c");
  await waitFor(() => expect(rows()[1]).toContain("Project c"));
  expect(screen.queryByRole("alert")).toBeNull();
});

it("keeps the queue up to date by itself", async () => {
  vi.useFakeTimers();
  const get = vi.spyOn(load, "getQueue").mockResolvedValue({ items: [], model_down_since: null, model_problem: null });
  render(<QueuePanel version={0} />);
  await act(() => vi.advanceTimersByTimeAsync(20_000));
  expect(get).toHaveBeenCalledTimes(3);
});

it.each([
  [{ ahead: 0, model_down: false }, "this is the next one"], [{ ahead: 2, model_down: false }, "2 audits before yours"],
  [{ ahead: 2, model_down: true }, "the AI model is not answering"],
])("tells the person where their audit stands: %o", (place, text) => {
  render(<QueueNotice place={place} />);
  expect(screen.getByRole("status")).toHaveTextContent(text);
});
