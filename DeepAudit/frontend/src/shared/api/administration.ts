import { apiClient } from "./serverClient";

export interface Branding {
  name: string;
  show_name: boolean;
  logo: string | null;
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

export async function updateBranding(input: Pick<Branding, "name" | "show_name">) {
  return (await apiClient.put<Branding>("/branding", input)).data;
}

export async function uploadLogo(file: File) {
  const body = new FormData();
  body.append("file", file);
  return (await apiClient.put<Branding>("/branding/logo", body, { headers: { "Content-Type": "multipart/form-data" } })).data;
}

export async function removeLogo() {
  return (await apiClient.delete<Branding>("/branding/logo")).data;
}

export async function getAdminEvents(params: { skip: number; limit: number }) {
  return (await apiClient.get<{ items: AdminEvent[]; total: number }>("/admin/events", { params })).data;
}

export async function getUserActivity(id: string) {
  return (await apiClient.get<UserActivity>(`/admin/users/${id}/activity`)).data;
}
