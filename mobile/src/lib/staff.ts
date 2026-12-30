import type { CasePhotoMeta, ClosureReports, ClosureResult, GrievanceDetail, NewTasks, QueueRow } from "../../../frontend/src/api/types";
import { call, path, upload } from "./api";

const get = <T,>(url: string) => call<T>(url, {}, true);
const G = (id: string) => `/api/grievances/${path(id)}`;

export type Stage = "before" | "after";
export interface StagedPhoto { uri: string; stage: Stage }

/** What the officer screen of the app asks the server; the same addresses and answers as the website. */
export const staff = {
  newTasks: (after: number) => get<NewTasks>(`/api/officers/me/tasks?after=${after}`),
  queue: () => get<QueueRow[]>("/api/grievances"),
  grievance: (id: string) => get<GrievanceDetail>(G(id)),
  casePhotos: (id: string) => get<CasePhotoMeta[]>(`${G(id)}/photos`),
  closureReports: (id: string) => get<ClosureReports>(`${G(id)}/closure-reports`),
  closureReport: async (id: string, { photos, ...b }: { officer_id: string; action_text: string; photos: StagedPhoto[]; taken_at?: string; lat?: number; lon?: number }) =>
    call<ClosureResult>(`${G(id)}/closure-report`, await upload([...Object.entries(b), ...photos.flatMap((p) => [["stages", p.stage], ["files", { uri: p.uri }]] as [string, string | { uri: string }][])]), true),
};
