import type { AxiosError } from "axios";
import { apiClient } from "./serverClient";

export type ProviderCategory = "international" | "aggregator" | "china" | "local" | "custom";
export type ReasoningEffort = "" | "none" | "low" | "medium" | "high" | "xhigh" | "max";

export interface ModelProvider {
  id: string;
  name: string;
  category: ProviderCategory;
  defaultModel: string;
  models: string[];
  defaultBaseUrl: string;
  requiresApiKey: boolean;
  requiresBaseUrl: boolean;
  supportsReasoningEffort: boolean;
}

/** Réglages sans secret : la clé et les en-têtes ne reviennent jamais du serveur. */
export interface ModelSettings {
  llmProvider: string;
  llmModel: string;
  llmBaseUrl: string;
  llmVerifyTls: boolean;
  llmReasoningEffort: ReasoningEffort;
  llmTemperature: number;
  llmTopP: number | null;
  llmMaxTokens: number;
  llmTimeout: number;
  llmFirstTokenTimeout: number;
  llmStreamTimeout: number;
  agentTimeout: number;
  subAgentTimeout: number;
  toolTimeout: number;
}

/** `null` garde la valeur enregistrée, un texte vide l'efface. */
export interface ModelUpdate extends ModelSettings {
  llmApiKey: string | null;
  llmCustomHeaders: string | null;
}

export interface ModelCandidate { user_id: string; name: string; provider: string; model: string; address: string }

export interface SharedModel {
  source: "screen" | "server" | "none";
  ready: boolean;
  settings: ModelSettings;
  has_key: boolean;
  has_headers: boolean;
  key_unreadable: boolean;
  server_key: boolean;
  tls_check_off_by_server: boolean;
  allow_custom_addresses: boolean;
  updated_by: string | null;
  updated_at: string | null;
  candidates: ModelCandidate[];
  personal_keys: number;
}

export interface ModelTest { success: boolean; message: string; model?: string | null; debug?: Record<string, unknown> | null }

export async function getModel() {
  return (await apiClient.get<SharedModel>("/model")).data;
}

export async function getModelProviders() {
  return (await apiClient.get<{ providers: ModelProvider[] }>("/model/providers")).data.providers;
}

export async function getModelStatus() {
  return (await apiClient.get<{ ready: boolean; reason: string | null }>("/model/status")).data;
}

export async function testModel(input: ModelUpdate) {
  return (await apiClient.post<ModelTest>("/model/test", input)).data;
}

export async function updateModel(input: ModelUpdate) {
  return (await apiClient.put<SharedModel>("/model", input)).data;
}

export async function adoptModel(userId: string) {
  return (await apiClient.post<SharedModel>("/model/adopt", { user_id: userId })).data;
}

export async function resetModel() {
  return (await apiClient.delete<SharedModel>("/model")).data;
}

export async function erasePersonalKeys() {
  return (await apiClient.delete<SharedModel>("/model/personal-keys")).data;
}

/** L'explication du serveur, ou `undefined` s'il n'a rien dit. */
export function serverReason(error: unknown) {
  const detail = (error as AxiosError<{ detail?: string | { msg?: string }[] }>).response?.data?.detail;
  const text = Array.isArray(detail) ? detail[0]?.msg : detail;
  return typeof text === "string" ? text.replace(/^Value error, /, "") : undefined;
}
