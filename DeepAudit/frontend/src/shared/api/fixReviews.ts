/** Suivi des corrections entre deux versions d'un projet. */

import type { QueuePlace } from "./load";
import { uiLocale } from "@/i18n";
import { downloadBlob } from "@/shared/utils/utils";
import { apiClient } from "./serverClient";

export type FixVerdict = "fixed" | "still_present" | "needs_review";
export type FixReviewStatus = "preparing" | "ready" | "running" | "completed" | "failed" | "cancelled";
export type FixReviewMode = "both" | "fixes" | "new";
export type SandboxScope = "high" | "all" | "none" | "off";

export interface FixCounts extends Record<FixVerdict, number> {
  total: number; unchecked: number; regressions: number; new: number;
}

export interface FixReviewSummary {
  id: string; project_id: string; number: number; base_task_id: string | null; base_review_id: string | null;
  branch_name: string | null; source_label: string | null; status: FixReviewStatus; mode: FixReviewMode;
  sandbox_scope: SandboxScope; model_name?: string | null; token_budget: number | null; tokens_used: number; error_message: string | null;
  audit_task_id: string | null; created_at: string; started_at: string | null; completed_at: string | null;
  counts: FixCounts;
}

export interface FixChanges {
  known: boolean; files_total: number; outline?: boolean; added?: string[]; modified?: string[]; deleted?: string[];
  moved?: [string, string][]; cosmetic?: number; unchanged?: number;
  routes_added?: { label: string; file: string }[]; routes_removed?: { label: string; file: string }[];
  dependencies?: { file: string; name: string; before: string | null; after: string | null }[];
  same_code?: boolean; other_project?: boolean; mostly_new?: boolean;
}

export interface FixReviewItem {
  id: string; status: "pending" | "running" | "done" | "failed" | "skipped"; error_message: string | null;
  title: string; severity: string; file: string | null; line: number | null; code: string | null; code_line: number | null;
  description: string | null; suggestion: string | null; previous_verdict: FixVerdict | null; verdict: FixVerdict | null;
  final_verdict: FixVerdict | null; method: "test" | "reading" | null; reasoning: string | null;
  evidence: { file: string; line: number; code: string }[]; remaining: string[]; notes: string[]; test_output: string | null;
  regression: boolean; manual_verdict: FixVerdict | null; manual_comment: string | null; manual_by: string | null; manual_at: string | null;
}

export interface NewFinding {
  id: string; task_id: string; title: string; severity: string; file: string | null; line: number | null;
  description: string | null; code: string | null; suggestion: string | null; verified: boolean;
}

export interface FixReview extends FixReviewSummary {
  warnings: string[]; changes: FixChanges | null; items: FixReviewItem[]; new_findings: NewFinding[]; audit_status: string | null;
  queue?: QueuePlace | null;
}

const root = "/fix-reviews";

export const listFixReviews = async (projectId: string): Promise<FixReviewSummary[]> =>
  (await apiClient.get(`${root}/`, { params: { project_id: projectId } })).data;

export const getFixReview = async (id: string): Promise<FixReview> => (await apiClient.get(`${root}/${id}`)).data;

export const createFixReview = async (body: {
  project_id: string; base_task_id?: string; base_review_id?: string; branch_name?: string;
}): Promise<FixReview> => (await apiClient.post(`${root}/`, body)).data;

export const startFixReview = async (id: string, body: {
  mode: FixReviewMode; sandbox_scope: SandboxScope; token_budget?: number;
}): Promise<FixReview> => (await apiClient.post(`${root}/${id}/start`, body)).data;

export const resumeFixReview = async (id: string): Promise<FixReview> => (await apiClient.post(`${root}/${id}/resume`, {})).data;
export const cancelFixReview = async (id: string): Promise<FixReview> => (await apiClient.post(`${root}/${id}/cancel`)).data;
export const deleteFixReview = async (id: string): Promise<void> => { await apiClient.delete(`${root}/${id}`); };

export const retryFixItem = async (id: string, itemId: string): Promise<FixReview> =>
  (await apiClient.post(`${root}/${id}/items/${itemId}/retry`)).data;

export const setFixVerdict = async (id: string, itemId: string, verdict: FixVerdict | null, comment = ""): Promise<FixReviewItem> =>
  (await apiClient.patch(`${root}/${id}/items/${itemId}`, { verdict, comment })).data;

export async function uploadBaseZip(taskId: string, file: File): Promise<{ exact: boolean }> {
  const form = new FormData();
  form.append("task_id", taskId);
  form.append("file", file);
  return (await apiClient.post(`${root}/base-zip`, form, { headers: { "Content-Type": "multipart/form-data" } })).data;
}

export async function downloadFixReport(review: Pick<FixReview, "id" | "number">): Promise<void> {
  const response = await apiClient.get(`${root}/${review.id}/report`, { params: { locale: uiLocale() }, responseType: "blob" });
  downloadBlob(new Blob([response.data]), `suivi-v${review.number}-${review.id.slice(0, 8)}.pdf`);
}
