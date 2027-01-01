import { apiClient } from "./serverClient";

export type LogoAlign = "left" | "center" | "right";
export type LogoSize = "small" | "medium" | "large";

export interface BrandLayout {
  menu_align: LogoAlign;
  login_align: LogoAlign;
  report_align: LogoAlign;
  logo_size: LogoSize;
  logo_white_background: boolean;
}

export interface Branding extends BrandLayout {
  name: string;
  show_name: boolean;
  logo: string | null;
  /** Onglet du navigateur. Sans icône propre, le logo est utilisé. */
  icon: string | null;
  tab_name: string | null;
}

export interface AdminEvent {
  id: string;
  actor: string;
  action: string;
  target: string | null;
  detail: string | null;
  created_at: string;
}

interface Meter { used: number; limit: number | null }

export interface UserActivity {
  projects: number;
  audits: number;
  usage: { audits: Meter; instant: Meter; concurrent_audits: Meter; tokens_per_audit: number | null };
}

export async function getBranding() {
  return (await apiClient.get<Branding>("/branding")).data;
}

export async function updateBranding(input: Omit<Branding, "logo" | "icon">) {
  return (await apiClient.put<Branding>("/branding", input)).data;
}

export async function uploadBrandImage(kind: "logo" | "icon", file: Blob) {
  const body = new FormData();
  body.append("file", file, kind);
  return (await apiClient.put<Branding>(`/branding/${kind}`, body, { headers: { "Content-Type": "multipart/form-data" } })).data;
}

export async function removeBrandImage(kind: "logo" | "icon") {
  return (await apiClient.delete<Branding>(`/branding/${kind}`)).data;
}

export async function getAdminEvents(params: { skip: number; limit: number }) {
  return (await apiClient.get<{ items: AdminEvent[]; total: number }>("/admin/events", { params })).data;
}

export async function getUserActivity(id: string) {
  return (await apiClient.get<UserActivity>(`/admin/users/${id}/activity`)).data;
}
