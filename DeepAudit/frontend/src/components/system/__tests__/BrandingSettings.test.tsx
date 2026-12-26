import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { AppWrapper } from "@/components/layout/PageMeta";
import PageMeta from "@/components/layout/PageMeta";
import { apiClient } from "@/shared/api/serverClient";
import { BrandingProvider } from "@/shared/context/BrandingContext";
import { BrandingSettings } from "../BrandingSettings";

const logo = "data:image/png;base64,AAAA";
beforeEach(() => { localStorage.removeItem("branding"); });
afterEach(() => { vi.restoreAllMocks(); localStorage.removeItem("branding"); });

it("applies the saved name and logo to the page title, the tab icon and the preview", async () => {
  vi.spyOn(apiClient, "get").mockResolvedValue({ data: { name: "DeepAudit", show_name: true, logo: null } });
  const put = vi.spyOn(apiClient, "put")
    .mockResolvedValueOnce({ data: { name: "Audit Interne", show_name: true, logo: null } })
    .mockResolvedValueOnce({ data: { name: "Audit Interne", show_name: true, logo } });
  render(<BrandingProvider><AppWrapper><PageMeta title="Projets" /><BrandingSettings /></AppWrapper></BrandingProvider>);
  const user = userEvent.setup();
  const name = screen.getByLabelText("Nom de l'application");
  await user.clear(name);
  expect(screen.getByRole("button", { name: "Enregistrer les modifications" })).toBeDisabled();
  await user.type(name, "Audit Interne");
  expect(within(screen.getByRole("region", { name: "Aperçu" })).getAllByText(/Audit Interne/)).toHaveLength(3);
  await user.click(screen.getByRole("button", { name: "Enregistrer les modifications" }));
  expect(put).toHaveBeenCalledWith("/branding", { name: "Audit Interne", show_name: true });
  await waitFor(() => expect(document.title).toBe("Projets - Audit Interne"));

  await user.upload(screen.getByLabelText("Logo"), new File(["x"], "logo.png", { type: "image/png" }));
  await waitFor(() => expect(screen.getByAltText("Logo actuel")).toHaveAttribute("src", logo));
  expect((put.mock.calls[1][1] as FormData).get("file")).toBeInstanceOf(File);
  await waitFor(() => expect(document.querySelector('link[rel="icon"]')).toHaveAttribute("href", logo));
  expect(JSON.parse(localStorage.getItem("branding")!).name).toBe("Audit Interne");
});
