import { apiClient } from "./serverClient";

export interface LoadLimits {
  parallel_audits: number;
  /** `null` : pas de limite par personne. */
  audits_per_person: number | null;
  agents_per_audit: number;
  /** Analyse fichier par fichier. */
  scan_requests: number;
  scan_gap_ms: number;
}

export interface Load extends LoadLimits { running: number; waiting: number; model_down_since: string | null }

export interface QueueItem {
  id: string;
  kind: "audit" | "review" | "zip_scan" | "repository_scan" | "planned";
  work_id: string;
  project: string;
  person: string;
  queued_at: string;
  started_at: string | null;
}

export interface Queue { items: QueueItem[]; model_down_since: string | null; model_problem: string | null }

/** Place d'un audit qui attend : combien passent avant, et si c'est le modèle d'IA qui bloque. */
export interface QueuePlace { ahead: number; model_down: boolean }

export async function getLoad() {
  return (await apiClient.get<Load>("/load")).data;
}

export async function updateLoad(limits: LoadLimits) {
  return (await apiClient.put<Load>("/load", limits)).data;
}

export async function getQueue() {
  return (await apiClient.get<Queue>("/load/queue")).data;
}

export async function moveFirst(ticketId: string) {
  return (await apiClient.post<Queue>(`/load/queue/${ticketId}/first`)).data;
}
