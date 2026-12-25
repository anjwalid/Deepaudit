import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it } from "vitest";
import i18n, { resources } from "@/i18n";
import PageMeta, { AppWrapper } from "@/components/layout/PageMeta";
import { LanguageToggle } from "@/components/ui/language-toggle";
import { severityLabels } from "@/pages/AgentAudit/workbench";

afterEach(async () => { await act(() => i18n.changeLanguage("fr")); });

it("normalizes regional languages and updates live controls, metadata and utility labels", async () => {
  await i18n.changeLanguage("fr-CA");
  render(<AppWrapper><LanguageToggle /><PageMeta titleKey="common:projects" /></AppWrapper>);
  const user = userEvent.setup();
  expect(document.documentElement.lang).toBe("fr");
  expect(severityLabels.critical).toBe("Critique");
  await user.click(screen.getByRole("button", { name: "EN" }));
  expect(document.documentElement.lang).toBe("en");
  expect(localStorage.getItem("deepaudit_ui_lang")).toBe("en");
  expect(screen.getByRole("button", { name: "EN" })).toHaveAttribute("aria-pressed", "true");
  await waitFor(() => expect(document.title).toBe("Projects - DeepAudit"));
  expect(severityLabels.critical).toBe("Critical");
  await user.click(screen.getByRole("button", { name: "FR" }));
  await waitFor(() => expect(document.title).toBe("Projets - DeepAudit"));
  await act(() => i18n.changeLanguage("en-GB"));
  expect(i18n.resolvedLanguage).toBe("en");
});

it("has the same nonempty keys in every namespace", () => {
  expect(Object.keys(resources.en).sort()).toEqual(Object.keys(resources.fr).sort());
  for (const ns of Object.keys(resources.fr) as (keyof typeof resources.fr)[]) {
    expect(Object.keys(resources.en[ns]).sort()).toEqual(Object.keys(resources.fr[ns]).sort());
    for (const value of [...Object.values(resources.en[ns]), ...Object.values(resources.fr[ns])]) {
      expect(value.trim()).not.toBe("");
    }
  }
});
