import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import BrandMark from "@/components/layout/BrandMark";
import PageMeta, { AppWrapper } from "@/components/layout/PageMeta";
import type { Branding } from "@/shared/api/administration";
import { apiClient } from "@/shared/api/serverClient";
import { BrandingProvider, defaultBranding } from "@/shared/context/BrandingContext";
import * as svg from "@/shared/utils/svg";
import { BrandingSettings } from "../BrandingSettings";

const [logo, icon] = ["data:image/png;base64,AAAA", "data:image/png;base64,BBBB"];
let server: Branding;
beforeEach(() => {
  localStorage.removeItem("branding");
  server = { ...defaultBranding };
  vi.spyOn(apiClient, "get").mockImplementation(async () => ({ data: server }));
});
afterEach(() => { vi.restoreAllMocks(); localStorage.removeItem("branding"); });

/** Le serveur garde ce qu'on lui envoie, comme le vrai. */
function serve() {
  return {
    put: vi.spyOn(apiClient, "put").mockImplementation(async (path, body) => {
      server = path === "/branding/logo" ? { ...server, logo } : path === "/branding/icon" ? { ...server, icon } : { ...server, ...(body as Branding) };
      return { data: server };
    }),
    remove: vi.spyOn(apiClient, "delete").mockImplementation(async path => {
      server = { ...server, [path.endsWith("icon") ? "icon" : "logo"]: null };
      return { data: server };
    }),
  };
}

async function open() {
  render(<BrandingProvider><AppWrapper><PageMeta title="Projets" /><BrandingSettings /></AppWrapper></BrandingProvider>);
  await screen.findByLabelText("Nom de l'application");
  return userEvent.setup();
}
const save = () => screen.getByRole("button", { name: "Enregistrer les modifications" });
const tab = () => document.querySelector('link[rel="icon"]');
const picture = (name: string, type = "image/png") => new File(["x"], name, { type });

it("applies the saved name and logo to the page title, the tab icon and the preview", async () => {
  const { put } = serve();
  const user = await open();
  expect(save()).toBeDisabled();
  const name = screen.getByLabelText("Nom de l'application");
  await user.clear(name);
  expect(save()).toBeDisabled();
  await user.type(name, "Audit Interne");
  await user.upload(screen.getByLabelText("Logo"), picture("logo.png"));
  // On voit le résultat avant d'enregistrer, et rien n'est encore envoyé.
  await waitFor(() => expect(screen.getByAltText("Logo actuel")).toHaveAttribute("src", expect.stringMatching(/^data:image\/png/)));
  expect(within(screen.getByRole("region", { name: "Aperçu" })).getAllByText(/Audit Interne/)).toHaveLength(4);
  expect(put).not.toHaveBeenCalled();
  await user.click(save());
  await waitFor(() => expect(document.title).toBe("Projets - Audit Interne"));
  expect(put.mock.calls.map(call => call[0])).toEqual(["/branding/logo", "/branding"]);
  expect(tab()).toHaveAttribute("href", logo);
  expect(JSON.parse(localStorage.getItem("branding")!).name).toBe("Audit Interne");
  await waitFor(() => expect(save()).toBeDisabled());
});

it("gives the browser tab its own icon and text", async () => {
  server = { ...server, logo };
  const { put, remove } = serve();
  const user = await open();
  await user.upload(screen.getByLabelText("Icône de l'onglet"), picture("icon.ico", "image/x-icon"));
  await user.type(screen.getByLabelText("Texte de l'onglet"), "Audit Équipe");
  await waitFor(() => expect(save()).toBeEnabled());
  await user.click(save());
  await waitFor(() => expect(document.title).toBe("Projets - Audit Équipe"));
  expect(tab()).toHaveAttribute("href", icon);
  expect(put.mock.calls.map(call => call[0])).toEqual(["/branding/icon", "/branding"]);
  expect(screen.getByAltText("Logo actuel")).toHaveAttribute("src", logo);
  await user.click(screen.getByRole("button", { name: "Retirer l'icône" }));
  await user.click(save());
  await waitFor(() => expect(tab()).toHaveAttribute("href", logo));
  expect(remove).toHaveBeenCalledWith("/branding/icon");
});

it("turns an SVG into pixels before sending it", async () => {
  const { put } = serve();
  const png = new Blob(["pixels"], { type: "image/png" });
  const convert = vi.spyOn(svg, "svgToPng").mockResolvedValueOnce(png).mockRejectedValueOnce(new Error("svg"));
  const user = await open();
  await user.upload(screen.getByLabelText("Logo"), picture("logo.svg", "image/svg+xml"));
  await waitFor(() => expect(save()).toBeEnabled());
  await user.click(save());
  await waitFor(() => expect(put).toHaveBeenCalledTimes(2));
  expect(convert).toHaveBeenCalledWith(expect.any(File), 960, 480);
  expect(((put.mock.calls[0][1] as FormData).get("file") as File).type).toBe("image/png");
  // Un SVG abîmé ne remplace rien.
  await user.upload(screen.getByLabelText("Logo"), picture("casse.svg", "image/svg+xml"));
  await waitFor(() => expect(convert).toHaveBeenCalledTimes(2));
  expect(save()).toBeDisabled();
});

it("places, sizes and resets the logo", async () => {
  const { put } = serve();
  const user = await open();
  const pick = (group: string, choice: string) => user.click(within(screen.getByRole("radiogroup", { name: group })).getByRole("radio", { name: choice }));
  await pick("Position dans le menu", "Milieu");
  await pick("Position sur la page de connexion", "Droite");
  await pick("Position dans les PDF", "Gauche");
  await pick("Taille", "Grand");
  await pick("Fond du logo", "Transparent");
  await user.click(save());
  await waitFor(() => expect(put).toHaveBeenCalledWith("/branding", {
    name: "DeepAudit", tab_name: null, show_name: true, menu_align: "center", login_align: "right", report_align: "left", logo_size: "large", logo_white_background: false,
  }));
  await waitFor(() => expect(save()).toBeDisabled());
  await user.click(screen.getByRole("button", { name: "Réglages de départ" }));
  expect(screen.getByText("Pas encore enregistré")).toBeVisible();
  expect(within(screen.getByRole("radiogroup", { name: "Position dans les PDF" })).getByRole("radio", { name: "Droite" })).toBeChecked();
});

it("shows the tab icon when the menu is folded", () => {
  const { container, rerender } = render(<BrandMark compact branding={{ ...defaultBranding, logo, icon }} />);
  expect([...container.querySelectorAll("img")].map(image => image.getAttribute("src"))).toEqual([logo, icon]);
  rerender(<BrandMark compact branding={{ ...defaultBranding, logo }} />);
  expect(container.querySelectorAll("img")).toHaveLength(1);
});

it("reads the size of any SVG", () => {
  const size = (attributes: string) => svg.svgSize(new DOMParser().parseFromString(`<svg xmlns="http://www.w3.org/2000/svg" ${attributes}/>`, "image/svg+xml").documentElement);
  expect(size('viewBox="0 0 300 80" width="1" height="1"')).toEqual([300, 80]);
  expect(size('width="64px" height="32px"')).toEqual([64, 32]);
  expect(size('width="100%"')).toEqual([300, 150]);
});
