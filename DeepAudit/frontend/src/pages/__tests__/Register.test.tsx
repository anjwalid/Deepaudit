import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { apiClient } from "@/shared/api/serverClient";
import Register from "../Register";

vi.mock("@/shared/context/BrandingContext", () => ({ defaultLogo: "/logo.png", useBranding: () => ({ branding: { name: "DeepAudit", show_name: true, logo: null } }) }));
afterEach(() => vi.restoreAllMocks());

it.each([[false, true], [true, false]])("with registration open=%s, sends the visitor back to sign in: %s", async (open, redirected) => {
  const get = vi.spyOn(apiClient, "get").mockResolvedValue({ data: { publicRegistrationEnabled: open } });
  render(<MemoryRouter initialEntries={["/register"]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
    <Routes><Route path="/register" element={<Register />} /><Route path="/login" element={<p>sign in page</p>} /></Routes>
  </MemoryRouter>);
  await waitFor(() => expect(get).toHaveBeenCalled());
  if (redirected) expect(await screen.findByText("sign in page")).toBeVisible();
  else expect(screen.queryByText("sign in page")).toBeNull();
});
