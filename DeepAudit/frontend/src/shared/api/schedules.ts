/** Planning : audits prévus, répétés, et calendrier de tous les audits. */

import type { SandboxLevel } from "./agentTasks";
import type { FixCounts } from "./fixReviews";
import { apiClient } from "./serverClient";

export type ScheduleKind = "audit" | "follow_up";
export type Repeat = "none" | "daily" | "weekly" | "monthly";
export type EventState = "planned" | "waiting" | "running" | "completed" | "failed" | "cancelled" | "skipped" | "missed";

export interface ScheduleOptions {
  verification_level?: SandboxLevel; token_budget?: number | null; max_minutes?: number | null; branch_name?: string | null;
}

export interface ScheduleBody {
  project_id: string; name?: string; kind: ScheduleKind; start_date: string; time: string; timezone: string;
  repeat: Repeat; weekdays: number[]; options: ScheduleOptions;
}

export interface Schedule extends Omit<ScheduleBody, "name"> {
  id: string; name: string | null; project_name: string; enabled: boolean; stop_reason: string | null;
  next_run_at: string | null; created_by: string; can_edit: boolean;
}

export interface CalendarEvent {
  id: string; kind: ScheduleKind | "simple"; state: EventState; at: string; end: string | null; by: string;
  project_id: string; project_name: string; schedule_id: string | null; run_id: string | null; link: string | null;
  reason: string | null; findings: number | null; critical: number | null; repeat: Repeat;
  verification_level: SandboxLevel | null; can_edit: boolean; counts: FixCounts | null;
}

const root = "/schedules";

/** Le fuseau du navigateur : 22h veut dire 22h pour la personne qui planifie. */
export const localZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";

export const getCalendar = async (start: Date, end: Date, projectId?: string): Promise<CalendarEvent[]> =>
  (await apiClient.get(`${root}/calendar`, { params: { start: start.toISOString(), end: end.toISOString(), ...(projectId && { project_id: projectId }) } })).data;

export const getPlanningBadge = async (): Promise<{ today: number; problem_at: string | null }> =>
  (await apiClient.get(`${root}/badge`, { params: { timezone: localZone() } })).data;

export const listSchedules = async (projectId: string): Promise<Schedule[]> =>
  (await apiClient.get(`${root}/`, { params: { project_id: projectId } })).data;

export const createSchedule = async (body: ScheduleBody): Promise<Schedule> => (await apiClient.post(`${root}/`, body)).data;
export const updateSchedule = async (id: string, body: ScheduleBody): Promise<Schedule> => (await apiClient.patch(`${root}/${id}`, body)).data;
export const pauseSchedule = async (id: string): Promise<Schedule> => (await apiClient.post(`${root}/${id}/pause`)).data;
export const resumeSchedule = async (id: string): Promise<Schedule> => (await apiClient.post(`${root}/${id}/resume`)).data;

export const moveSchedule = async (id: string, at: string, toDate: string, scope: "one" | "all"): Promise<Schedule> =>
  (await apiClient.put(`${root}/${id}/move`, { at, to_date: toDate, scope })).data;
export const restoreSchedule = async (id: string, day: string, movedId: string): Promise<void> => {
  await apiClient.put(`${root}/${id}/restore`, { day, moved_id: movedId });
};

/** `at` : retirer seulement cette date d'un planning répété. */
export const deleteSchedule = async (id: string, at?: string): Promise<void> => {
  await apiClient.delete(`${root}/${id}`, { params: at ? { at } : undefined });
};

export const launchRun = async (id: string): Promise<void> => { await apiClient.put(`${root}/runs/${id}/launch`); };
export const removeRun = async (id: string): Promise<void> => { await apiClient.delete(`${root}/runs/${id}`); };
