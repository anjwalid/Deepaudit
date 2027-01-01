import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import i18n from "@/i18n";
import { api } from "@/shared/api/database";
import { apiClient } from "@/shared/api/serverClient";
import * as ssh from "@/shared/api/sshKeys";
import { SystemConfig } from "../SystemConfig";
import * as aiModel from "@/shared/api/aiModel";
import type { UserConfigResponse } from "@/shared/api/userConfig";

const auth = { isAdmin: false };
vi.mock("@/shared/context/AuthContext", () => ({ useAuth: () => auth }));

const initial: UserConfigResponse = { id: "", user_id: "test", created_at: "", otherConfig: { outputLanguage: "fr-FR" } };

beforeEach(async () => {
  auth.isAdmin = false;
  await i18n.changeLanguage("en-US");
  vi.spyOn(api, "getUserConfig").mockResolvedValue(initial);
  vi.spyOn(aiModel, "getModelStatus").mockResolvedValue({ ready: true, reason: null });
  vi.spyOn(api, "updateUserConfig").mockImplementation(async patch => ({ ...initial, ...patch }));
  vi.spyOn(ssh, "getSSHKey").mockResolvedValue({ has_key: false });
});
afterEach(() => { vi.restoreAllMocks(); });

async function openSettings() {
  render(<SystemConfig />, { wrapper: MemoryRouter });
  await waitFor(() => expect(screen.getByLabelText("Maximum files to analyze")).toBeEnabled());
  return userEvent.setup();
}

it.each([true, false])("restricts clearing global SSH hosts to administrators (admin=%s)", async isAdmin => {
  auth.isAdmin = isAdmin;
  vi.mocked(ssh.getSSHKey).mockResolvedValue({ has_key: true, public_key: "public" });
  const user = await openSettings();
  await user.click(screen.getByRole("tab", { name: "Git integration" }));
  expect(await screen.findByRole("button", { name: "Delete key" })).toBeEnabled();
  const clear = screen.queryByRole("button", { name: "Clear known_hosts" });
  if (isAdmin) expect(clear).toBeEnabled();
  else expect(clear).toBeNull();
});

it("returns null only for a missing configuration and propagates server and network failures", async () => {
  vi.mocked(api.getUserConfig).mockRestore();
  const get = vi.spyOn(apiClient, "get").mockRejectedValueOnce({ isAxiosError: true, response: { status: 404 } });
  await expect(api.getUserConfig()).resolves.toBeNull();
  for (const error of [{ isAxiosError: true, response: { status: 503 } }, new Error("offline")]) {
    get.mockRejectedValueOnce(error);
    await expect(api.getUserConfig()).rejects.toBe(error);
  }
});

it("blocks both save controls after a failed load and restores the saved settings on retry", async () => {
  vi.mocked(api.getUserConfig).mockRejectedValueOnce(new Error("offline"));
  const user = userEvent.setup();
  render(<SystemConfig />, { wrapper: MemoryRouter });
  expect(await screen.findByRole("alert")).toHaveTextContent("Could not load your saved settings");
  const files = screen.getByLabelText("Maximum files to analyze");
  fireEvent.change(files, { target: { value: "9" } });
  for (const button of screen.getAllByRole("button", { name: /^Save/i })) {
    expect(button).toBeDisabled();
    await user.click(button);
  }
  expect(api.updateUserConfig).not.toHaveBeenCalled();
  await user.click(screen.getByRole("button", { name: "Retry" }));
  await waitFor(() => expect(files).toHaveValue(0));
  expect(screen.queryByRole("alert")).toBeNull();
  fireEvent.change(files, { target: { value: "9" } });
  expect(screen.getByRole("button", { name: "Save" })).toBeEnabled();
});

it("leaves the AI model to the administrator", async () => {
  await openSettings();
  expect(screen.getByText("AI model: managed by your administrator.")).toBeVisible();
  expect(screen.queryByLabelText(/key/i)).toBeNull();
  expect(screen.getAllByRole("spinbutton")).toHaveLength(1);  // seulement le nombre de fichiers
  expect(screen.queryByRole("link", { name: "Open" })).toBeNull();
});

it("tells everyone why audits are refused, and gives administrators the way to fix it", async () => {
  auth.isAdmin = true;
  vi.mocked(aiModel.getModelStatus).mockResolvedValue({ ready: false, reason: "Aucun modèle" });
  await openSettings();
  expect(await screen.findByRole("alert")).toHaveTextContent("Aucun modèle");
  expect(screen.getByRole("link", { name: "Open" })).toHaveAttribute("href", "/admin?tab=model");
});

it.each([
  ["Analysis parameters", "Maximum files to analyze", "8", { maxAnalyzeFiles: 8 }],
  ["Git integration", "GitHub token (optional)", "personal-token", { githubToken: "personal-token" }],
  ["Git integration", "Gitblit token (optional)", "reader:secret", { gitblitToken: "reader:secret" }],
] as const)("saves only otherConfig after editing %s", async (tab, field, value, expected) => {
  const user = await openSettings();
  await user.click(screen.getByRole("tab", { name: tab }));
  fireEvent.change(screen.getByLabelText(field), { target: { value } });
  await user.click(screen.getByRole("button", { name: "Save" }));
  expect(api.updateUserConfig).toHaveBeenCalledWith({ otherConfig: expect.objectContaining(expected) });
});

it("loads, masks and updates the Bitbucket credential in Git integration", async () => {
  vi.mocked(api.getUserConfig).mockResolvedValue({ ...initial, otherConfig: { bitbucketToken: "repo-token" } });
  const user = await openSettings();
  await user.click(screen.getByRole("tab", { name: "Git integration" }));
  const input = screen.getByLabelText("Bitbucket token (optional)");
  expect(input).toHaveAttribute("type", "password");
  expect(input).toHaveValue("repo-token");
  fireEvent.change(input, { target: { value: "user:app_password" } });
  await user.click(screen.getByRole("button", { name: "Save" }));
  expect(api.updateUserConfig).toHaveBeenCalledWith({ otherConfig: expect.objectContaining({ bitbucketToken: "user:app_password" }) });
});
