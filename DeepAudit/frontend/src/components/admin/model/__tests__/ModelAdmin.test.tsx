import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import i18n from "@/i18n";
import * as aiModel from "@/shared/api/aiModel";
import type { ModelProvider, SharedModel } from "@/shared/api/aiModel";
import * as load from "@/shared/api/load";
import { ModelAdmin } from "../ModelAdmin";

const provider = (id: string, more: Partial<ModelProvider> = {}): ModelProvider => ({
  id, name: id, category: "international", defaultModel: `${id}-default`, models: [], defaultBaseUrl: `https://${id}.example/v1`,
  requiresApiKey: true, requiresBaseUrl: false, supportsReasoningEffort: true, ...more,
});
const providers = [
  provider("openai"), provider("ollama", { category: "local", requiresApiKey: false }),
  provider("openai_compatible", { category: "custom", requiresBaseUrl: true, defaultBaseUrl: "" }),
];
const shared: SharedModel = {
  source: "screen", ready: true, has_key: true, has_headers: true, key_unreadable: false, server_key: false, tls_check_off_by_server: false,
  allow_custom_addresses: true, updated_by: "Admin", updated_at: "2026-12-01T10:00:00Z", candidates: [], personal_keys: 0,
  settings: {
    llmProvider: "openai_compatible", llmModel: "shared-model", llmBaseUrl: "https://ai.example/v1", llmVerifyTls: true, llmReasoningEffort: "",
    llmTemperature: 0.1, llmTopP: null, llmMaxTokens: 4096, llmTimeout: 150000, llmFirstTokenTimeout: 180, llmStreamTimeout: 120,
    agentTimeout: 1800, subAgentTimeout: 1800, toolTimeout: 60,
  },
};

beforeEach(async () => {
  await i18n.changeLanguage("en-US");
  HTMLElement.prototype.scrollIntoView ??= () => {};
  vi.spyOn(aiModel, "getModel").mockResolvedValue(shared);
  vi.spyOn(load, "getLoad").mockResolvedValue({ parallel_audits: 2, audits_per_person: 1, agents_per_audit: 6, scan_requests: 3, scan_gap_ms: 2000, running: 0, waiting: 0, model_down_since: null });
  vi.spyOn(load, "getQueue").mockResolvedValue({ items: [], model_down_since: null, model_problem: null });
  vi.spyOn(aiModel, "getModelProviders").mockResolvedValue(providers);
  vi.spyOn(aiModel, "testModel").mockResolvedValue({ success: true, message: "OK" });
  vi.spyOn(aiModel, "updateModel").mockImplementation(async input => ({ ...shared, settings: { ...shared.settings, llmModel: input.llmModel } }));
});
afterEach(() => { vi.restoreAllMocks(); });

async function open() {
  render(<ModelAdmin />);
  await screen.findByLabelText("Model");
  return userEvent.setup();
}
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const save = () => screen.getByRole("button", { name: "Test and save" });

it("keeps the saved key and headers without ever receiving them", async () => {
  const user = await open();
  expect(screen.getByLabelText("Access key")).toHaveValue("");
  expect(screen.getByLabelText("Access key")).toHaveAttribute("placeholder", "Saved. Leave empty to keep it.");
  expect(save()).toBeDisabled();
  type("Model", "bigger-model");
  await user.click(save());
  expect(aiModel.updateModel).toHaveBeenCalledWith({ ...shared.settings, llmModel: "bigger-model", llmApiKey: null, llmCustomHeaders: null });
  await waitFor(() => expect(save()).toBeDisabled());
});

it("asks for the key again when the address changes", async () => {
  await open();
  type("Address", "https://ai.example/v1/");
  expect(save()).toBeEnabled();
  type("Address", "https://elsewhere.example/v1");
  expect(save()).toBeDisabled();
  expect(screen.getByText("The address changed: enter the key and the headers again.")).toBeVisible();
  type("Access key", "new-key");
  type("Extra headers (JSON, optional)", '{"X-Team": "a"}');
  expect(save()).toBeEnabled();
});

it("shows the server's reason and keeps what was typed when the model does not answer", async () => {
  vi.mocked(aiModel.updateModel).mockRejectedValue({ response: { data: { detail: "Rien n'a été enregistré. Clé refusée" } } });
  const user = await open();
  type("Model", "typed");
  await user.click(save());
  expect(await screen.findByRole("alert")).toHaveTextContent("Clé refusée");
  expect(screen.getByLabelText("Model")).toHaveValue("typed");
});

it("tests without saving and refuses invalid values", async () => {
  const user = await open();
  await user.click(screen.getByRole("button", { name: "Test only" }));
  expect(await screen.findByText("OK")).toBeVisible();
  expect(aiModel.updateModel).not.toHaveBeenCalled();
  type("Extra headers (JSON, optional)", "[]");
  expect(screen.getByRole("alert")).toHaveTextContent("JSON object");
  expect(screen.getByRole("button", { name: "Test only" })).toBeDisabled();
});

it("gives another provider its own address and key, and restores the saved one on the way back", async () => {
  await open();
  const choose = async (name: RegExp) => {
    fireEvent.keyDown(screen.getByRole("combobox", { name: "Provider" }), { key: "ArrowDown" });
    fireEvent.click(await screen.findByRole("option", { name }));
  };
  await choose(/Ollama/);
  expect(screen.queryByLabelText("Access key")).toBeNull();
  expect(screen.getByLabelText("Address (optional)")).toHaveValue("");
  expect(save()).toBeEnabled();
  await choose(/OpenAI-compatible/);
  expect(screen.getByLabelText("Address")).toHaveValue("https://ai.example/v1");
  expect(save()).toBeDisabled();
});

it.each([false, true])("warns when the certificate is no longer checked (off by server=%s)", async byServer => {
  if (byServer) vi.mocked(aiModel.getModel).mockResolvedValue({ ...shared, tls_check_off_by_server: true, settings: { ...shared.settings, llmVerifyTls: false } });
  const user = await open();
  const box = screen.getByRole("checkbox", { name: /TLS certificate/ });
  if (byServer) expect(box).toBeDisabled();
  else await user.click(box);
  expect(screen.getByRole("alert")).toHaveTextContent(byServer ? "turned off by the server" : "Verification is off");
});

it("lets an administrator pick one of the old models before erasing the personal keys", async () => {
  const candidates = [
    { user_id: "a", name: "First", provider: "openai", model: "m1", address: "" },
    { user_id: "b", name: "Second", provider: "openai_compatible", model: "m2", address: "https://two.example/v1" },
  ];
  vi.mocked(aiModel.getModel).mockResolvedValue({ ...shared, source: "none", ready: false, has_key: false, has_headers: false, candidates, personal_keys: 2 });
  vi.spyOn(aiModel, "adoptModel").mockResolvedValue({ ...shared, personal_keys: 2 });
  vi.spyOn(aiModel, "erasePersonalKeys").mockResolvedValue(shared);
  vi.spyOn(window, "confirm").mockReturnValue(true);
  const user = await open();
  expect(screen.getByRole("alert")).toHaveTextContent("every audit is refused");
  expect(screen.getByRole("button", { name: "Erase" })).toBeDisabled();
  await user.click(within(screen.getByText("m2").closest("li")!).getByRole("button", { name: "Use for everyone" }));
  expect(aiModel.adoptModel).toHaveBeenCalledWith("b");
  await waitFor(() => expect(screen.queryByText("m2")).toBeNull());
  await user.click(screen.getByRole("button", { name: "Erase" }));
  expect(aiModel.erasePersonalKeys).toHaveBeenCalledOnce();
  await waitFor(() => expect(screen.queryByRole("button", { name: "Erase" })).toBeNull());
});
