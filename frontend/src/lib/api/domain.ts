import { ApiError, apiFetch } from "@/lib/api/client";
import { env } from "@/lib/config/env";
import type { Investigation } from "@/features/overview/types";

export interface Account { id: string; email: string }
export interface Project { id: string; name: string; created_at: string }
export interface AreaOfInterest { id: string; project_id: string; name: string; geometry: GeoJSONGeometry; area_km2: number; created_at: string }
export interface GeoJSONGeometry { type: "Polygon" | "MultiPolygon"; coordinates: number[][][] | number[][][][] }
export interface InvestigationRecord {
  id: string; project_id: string; aoi_id: string | null; name: string; query: string;
  status: Investigation["status"]; saved: boolean; created_at: string; updated_at: string;
}
export interface SceneRecord { id: string; source_id: string; acquisition_time: string; crs: string; footprint: GeoJSONGeometry; state: string }
export interface JobRecord { id: string; kind: string; target_id: string; state: "queued" | "running" | "completed" | "failed" | "cancelled"; stage: string; progress: number; error: string | null }
export interface AnalysisRecord { id: string; investigation_id: string; before_scene_id: string; after_scene_id: string; status: string; valid_fraction: number | null; parameters: Record<string, unknown> }
export interface CandidateRecord { id: string; run_id: string; geometry: GeoJSONGeometry; area_m2: number; change_score: number; earliest_supported_at: string | null; observation_evidence: { scene_id: string; acquisition_time: string; coverage?: number; changed_fraction?: number; supported: boolean; unavailable?: boolean }[] | null; change_type: string; review_status: string; revision: number; experimental: boolean; predicted_type?: string; class_probabilities?: Record<string, number>; decision_bucket?: string; policy_version?: string; model_version?: string; prediction_evidence?: Record<string, unknown>; semantic_similarity?: number | null; semantic_embedding_id?: string | null; rank_score?: number; rank_method?: string }
export interface DecisionPolicyRecord { version: string; detector_version: string; classifier_version: string; status: string; class_thresholds: Record<string, number> }
export interface StagedScene { source_id: string; acquisition_time: string; assets: Record<string, string>; source?: string | null; license?: string | null; stac_item_sha256?: string | null; scene_id: string | null; state: string }
export interface SemanticHit { embedding_id: string; scene_id: string; source_id: string; acquisition_time: string; footprint: GeoJSONGeometry; tile_row: number; tile_col: number; quality_fraction: number; similarity: number; model_version: string; experimental: boolean }
export interface SearchRecord { id: string; investigation_id: string; query: string; status: string; results: SemanticHit[] | null; model_version: string }
export interface HighResCandidate { id: string; bbox: [number, number, number, number]; review_status: "unreviewed" | "confirmed" | "rejected"; reviewer_id: string | null }
export interface HighResPair { id: string; investigation_id: string; name: string; status: string; model_version: string | null; error: string | null; candidates: HighResCandidate[]; verified_count: number; created_at: string }

export function apiFailureMessage(detail: unknown): string | null {
  if (!detail || typeof detail !== "object") return null;
  const payload = detail as { error?: { message?: unknown }; detail?: unknown };
  if (typeof payload.error?.message === "string") return payload.error.message;
  if (typeof payload.detail === "string") return payload.detail;
  if (Array.isArray(payload.detail)) {
    const first = payload.detail[0] as { loc?: unknown; msg?: unknown } | undefined;
    if (first && typeof first.msg === "string") {
      const field = Array.isArray(first.loc) ? first.loc.filter((part) => part !== "body").join(".") : "area";
      return `${field || "area"}: ${first.msg}`;
    }
  }
  return null;
}

async function createAoi(projectId: string, name: string, geometry: GeoJSONGeometry): Promise<AreaOfInterest> {
  try {
    return await apiFetch<AreaOfInterest>(`/api/v1/projects/${projectId}/aois`, { method: "POST", body: JSON.stringify({ name, geometry }) });
  } catch (error) {
    if (error instanceof ApiError && error.status === 422) {
      const message = apiFailureMessage(error.detail) ?? "Area could not be saved. Check its boundary and size.";
      if (process.env.NODE_ENV !== "production") console.warn("AOI create failed:", message);
      throw new Error(message);
    }
    throw error;
  }
}

export const authApi = {
  setupRequired: () => apiFetch<{ setup_required: boolean }>("/api/v1/auth/setup-required"),
  me: () => apiFetch<Account>("/api/v1/auth/me"),
  login: (email: string, password: string, initial = false) => apiFetch<Account>(`/api/v1/auth/${initial ? "bootstrap" : "login"}`, { method: "POST", body: JSON.stringify({ email, password }) }),
  logout: () => apiFetch<{ status: string }>("/api/v1/auth/logout", { method: "POST" }),
};

export const projectApi = {
  list: () => apiFetch<Project[]>("/api/v1/projects"),
  create: (name: string) => apiFetch<Project>("/api/v1/projects", { method: "POST", body: JSON.stringify({ name }) }),
  aois: (projectId: string) => apiFetch<AreaOfInterest[]>(`/api/v1/projects/${projectId}/aois`),
  createAoi,
};

export const investigationApi = {
  list: () => apiFetch<InvestigationRecord[]>("/api/v1/investigations"),
  get: (id: string) => apiFetch<InvestigationRecord>(`/api/v1/investigations/${id}`),
  create: (projectId: string, name: string, query: string, aoiId: string | null = null) => apiFetch<InvestigationRecord>(`/api/v1/projects/${projectId}/investigations`, { method: "POST", body: JSON.stringify({ name, query, aoi_id: aoiId }) }),
  update: (id: string, update: Partial<Pick<InvestigationRecord, "name" | "query" | "aoi_id">>) => apiFetch<InvestigationRecord>(`/api/v1/investigations/${id}`, { method: "PATCH", body: JSON.stringify(update) }),
  save: (id: string, saved: boolean) => apiFetch<InvestigationRecord>(`/api/v1/investigations/${id}/saved`, { method: saved ? "PUT" : "DELETE" }),
};

export const imageryApi = {
  tileUrl: (sceneId: string) => `${env.apiBaseUrl}/api/v1/scenes/${encodeURIComponent(sceneId)}/tiles/{z}/{x}/{y}.png`,
  staged: () => apiFetch<StagedScene[]>("/api/v1/ingestions/staged"),
  ingest: (scene: StagedScene) => apiFetch<{ scene_id: string; job_id: string; status: string }>("/api/v1/ingestions", { method: "POST", body: JSON.stringify({ source_id: scene.source_id, acquisition_time: scene.acquisition_time, assets: scene.assets, source: scene.source, license: scene.license, stac_item_sha256: scene.stac_item_sha256 }) }),
  retry: (sceneId: string) => apiFetch<{ scene_id: string; job_id: string; status: string }>(`/api/v1/scenes/${sceneId}/retry`, { method: "POST" }),
  scenes: (projectId: string, aoiId: string) => apiFetch<SceneRecord[]>(`/api/v1/scenes?project_id=${encodeURIComponent(projectId)}&aoi_id=${encodeURIComponent(aoiId)}`),
  previewUrl: (sceneId: string, projectId: string, aoiId: string) => `${env.apiBaseUrl}/api/v1/scenes/${encodeURIComponent(sceneId)}/preview.png?project_id=${encodeURIComponent(projectId)}&aoi_id=${encodeURIComponent(aoiId)}`,
};

export const analysisApi = {
  create: (investigationId: string, beforeSceneId: string, afterSceneId: string, query: string, policyVersion?: string) => apiFetch<{ analysis_id: string; job_id: string; status: string }>("/api/v1/analyses", { method: "POST", body: JSON.stringify({ investigation_id: investigationId, before_scene_id: beforeSceneId, after_scene_id: afterSceneId, query, policy_version: policyVersion ?? null }) }),
  policies: () => apiFetch<DecisionPolicyRecord[]>("/api/v1/decision-policies"),
  jobs: (id: string) => apiFetch<JobRecord>(`/api/v1/jobs/${id}`),
  runs: (investigationId: string) => apiFetch<AnalysisRecord[]>(`/api/v1/investigations/${investigationId}/analyses`),
  run: (id: string) => apiFetch<AnalysisRecord>(`/api/v1/analyses/${id}`),
  candidates: (id: string, searchId?: string) => apiFetch<CandidateRecord[]>(`/api/v1/analyses/${id}/candidates${searchId ? `?search_id=${encodeURIComponent(searchId)}` : ""}`),
  review: (candidateId: string, decision: "confirm" | "reject" | "needs_more_info", expectedRevision: number, reason = "", changeType?: string) => apiFetch(`/api/v1/candidates/${candidateId}/reviews`, { method: "POST", body: JSON.stringify({ decision, expected_revision: expectedRevision, reason, change_type: changeType ?? null }) }),
  createExport: (runId: string) => apiFetch<{ export_id: string; job_id: string; status: string }>(`/api/v1/analyses/${runId}/exports`, { method: "POST" }),
  exportStatus: (exportId: string) => apiFetch<{ id: string; status: string; checksum_sha256: string | null }>(`/api/v1/exports/${exportId}`),
};

export const semanticApi = {
  index: (sceneId: string) => apiFetch<{ scene_id: string; job_id: string; status: string }>(`/api/v1/scenes/${sceneId}/embeddings`, { method: "POST" }),
  status: (sceneId: string) => apiFetch<{ scene_id: string; model_version: string; indexed_tiles: number }>(`/api/v1/scenes/${sceneId}/embeddings`),
  search: (investigationId: string, query: string, startTime?: string, endTime?: string) => apiFetch<{ search_id: string; job_id: string; status: string }>("/api/v1/searches", { method: "POST", body: JSON.stringify({ investigation_id: investigationId, query, start_time: startTime ?? null, end_time: endTime ?? null }) }),
  result: (id: string) => apiFetch<SearchRecord>(`/api/v1/searches/${id}`),
};

export const highresApi = {
  directory: (investigationId: string) => apiFetch<{ directory: string }>(`/api/v1/investigations/${investigationId}/highres-directory`),
  pairs: (investigationId: string) => apiFetch<HighResPair[]>(`/api/v1/investigations/${investigationId}/highres-pairs`),
  register: (investigationId: string, name: string) => apiFetch<HighResPair>(`/api/v1/investigations/${investigationId}/highres-pairs`, { method: "POST", body: JSON.stringify({ name }) }),
  detect: (pairId: string) => apiFetch<{ pair_id: string; job_id: string; status: string }>(`/api/v1/highres-pairs/${pairId}/detect`, { method: "POST" }),
  pair: (pairId: string) => apiFetch<HighResPair>(`/api/v1/highres-pairs/${pairId}`),
  review: (pairId: string, candidateId: string, decision: "confirm" | "reject") => apiFetch<HighResPair>(`/api/v1/highres-pairs/${pairId}/candidates/${candidateId}/review`, { method: "POST", body: JSON.stringify({ decision }) }),
  image: (pairId: string, kind: "before" | "after" | "overlay") => `${env.apiBaseUrl}/api/v1/highres-pairs/${pairId}/images/${kind}`,
  candidateImage: (pairId: string, candidateId: string, kind: "before" | "after") => `${env.apiBaseUrl}/api/v1/highres-pairs/${pairId}/candidates/${candidateId}/images/${kind}`,
};

/** Adapter for the existing cards until their view types are replaced with API types. */
export function toInvestigation(record: InvestigationRecord): Investigation {
  const age = (stamp: string) => Math.max(0, Math.floor((Date.now() - new Date(stamp).getTime()) / 60_000));
  return {
    id: record.id, name: record.name, query: record.query,
    aoi: record.aoi_id ? "Saved area of interest" : "Area not set",
    dateRange: "No analysis dates yet", sensor: "Sentinel-2", status: record.status,
    findingCount: 0, updatedMinsAgo: age(record.updated_at), createdMinsAgo: age(record.created_at),
  };
}
