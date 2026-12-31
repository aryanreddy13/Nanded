import type { CasePhotoMeta, ClosureReports, ClosureResult, GrievanceDetail, NewTasks, Place, PlaceChoice, QueueRow } from "../../../frontend/src/api/types";
import { call, path, post, upload } from "./api";

const get = <T,>(url: string) => call<T>(url, {}, true);
const G = (id: string) => `/api/grievances/${path(id)}`;

export type Stage = "before" | "after";
export interface StagedPhoto { uri: string; stage: Stage }

/** What the department screen of the app asks the server; the same addresses and answers as the website. */
export const staff = {
  newTasks: (after: number) => get<NewTasks>(`/api/officers/me/tasks?after=${after}`),
  queue: (sort?: "people") => get<QueueRow[]>(`/api/grievances${sort ? `?sort=${sort}` : ""}`),
  answerUpdate: (id: string, update: number, text: string) => call<{ id: number }>(`${G(id)}/updates/${update}/reply`, post({ text }), true),
  grievance: (id: string) => get<GrievanceDetail>(G(id)),
  places: (id: string) => get<Place[]>(`${G(id)}/places`),
  accept: (id: string) => call<{ status: string }>(`${G(id)}/accept`, post({}), true),
  transfer: (id: string, b: { department_id: string; category_id?: string; reason: string }) => call<{ state: string; why: string | null }>(`${G(id)}/transfer`, post(b), true),
  assign: (id: string, b: PlaceChoice) => call<{ status: string }>(`${G(id)}/assign`, { ...post(b), method: "PATCH" }, true),
  casePhotos: (id: string) => get<CasePhotoMeta[]>(`${G(id)}/photos`),
  closureReports: (id: string) => get<ClosureReports>(`${G(id)}/closure-reports`),
  closureReport: async (id: string, { photos, ...b }: { officer_id: string; action_text: string; photos: StagedPhoto[]; taken_at?: string; lat?: number; lon?: number }) =>
    call<ClosureResult>(`${G(id)}/closure-report`, await upload([...Object.entries(b), ...photos.flatMap((p) => [["stages", p.stage], ["files", { uri: p.uri }]] as [string, string | { uri: string }][])]), true),
};
