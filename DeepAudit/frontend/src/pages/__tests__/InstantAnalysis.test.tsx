import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import "@/i18n";
import InstantAnalysis from "../InstantAnalysis";

const post = vi.hoisted(() => vi.fn());
vi.mock("@/shared/api/serverClient", () => ({ apiClient: { post } }));
vi.mock("@/shared/api/prompts", () => ({ getPromptTemplates: async () => ({ items: [] }) }));

beforeEach(() => {
  window.scrollTo = vi.fn();
  Element.prototype.scrollIntoView = vi.fn();
  post.mockReset().mockResolvedValue({ data: { issues: [], quality_score: 90, language: "python", analysis_id: "a",
    summary: { total_issues: 0, critical_issues: 0 }, metrics: { complexity: 1, maintainability: 1, security: 1, performance: 1 } } });
});

it("analyses pasted code without asking for its language, then shows the detected one", async () => {
  const user = userEvent.setup();
  render(<InstantAnalysis />);
  await user.click(screen.getByPlaceholderText("Collez du code ou envoyez un fichier…"));
  await user.paste("def f(): pass");
  await user.click(screen.getByRole("button", { name: "Lancer l'analyse" }));
  await waitFor(() => expect(post).toHaveBeenCalledWith("/scan/instant", expect.objectContaining({ code: "def f(): pass", language: "auto" })));
  expect(await screen.findByText(/^Python, /)).toBeInTheDocument();
});

it("sends the name of an uploaded file, and forgets it once the text is edited", async () => {
  const user = userEvent.setup();
  const { container } = render(<InstantAnalysis />);
  await user.upload(container.querySelector<HTMLInputElement>("input[type=file]")!, new File(["puts 1"], "a.rb"));
  await screen.findByDisplayValue("puts 1");
  await user.click(screen.getByRole("button", { name: "Lancer l'analyse" }));
  await waitFor(() => expect(post).toHaveBeenLastCalledWith("/scan/instant", expect.objectContaining({ filename: "a.rb" })));
  await user.click(screen.getByPlaceholderText("Collez du code ou envoyez un fichier…"));
  await user.paste("package main");
  await user.click(screen.getByRole("button", { name: "Lancer l'analyse" }));
  await waitFor(() => expect(post).toHaveBeenLastCalledWith("/scan/instant", expect.objectContaining({ filename: undefined })));
});
