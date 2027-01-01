import { render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import i18n from "@/i18n";
import SettingsPage from "../Settings";

const auth = { isAdmin: false };
vi.mock("@/shared/context/AuthContext", () => ({ useAuth: () => auth }));
vi.mock("@/components/system/SystemConfig", () => ({ SystemConfig: () => <p>settings</p> }));
vi.mock("@/components/database/DatabaseManager", () => ({ DatabaseManager: () => <p>backup</p> }));
beforeEach(async () => { await i18n.changeLanguage("en-US"); });

it.each([false, true])("offers the personal backup to administrators only (admin=%s)", isAdmin => {
  auth.isAdmin = isAdmin;
  render(<SettingsPage />);
  expect(screen.getByText("settings")).toBeVisible();
  expect(screen.queryAllByRole("tab")).toHaveLength(isAdmin ? 2 : 0);
});
