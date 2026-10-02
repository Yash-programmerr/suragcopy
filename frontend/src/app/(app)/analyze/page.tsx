"use client";

import * as React from "react";
import { Suspense } from "react";
import Link from "next/link";
import Image from "next/image";
import { ArrowLeft, Hand, Layers, MapPinned, Pentagon, Ruler } from "lucide-react";

import { CoordinateReadout } from "@/components/geo/coordinate-readout";
import { MapSurface, type MapScale, type MapTool } from "@/components/geo/map-surface";
import { ScaleBar } from "@/components/geo/scale-bar";
import { Workspace } from "@/components/shell/workspace";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Field, SearchInput } from "@/components/ui/input";
import { IconButton } from "@/components/ui/icon-button";
import { Panel, PanelBody, PanelFooter, PanelHeader } from "@/components/ui/panel";
import { Select } from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { toast } from "@/components/ui/toast";
import { Skeleton } from "@/components/ui/skeleton";
import { Tooltip } from "@/components/ui/tooltip";
import { Divider } from "@/components/ui/divider";
import { useAnalysisContext } from "@/features/analyze/hooks/use-analysis-context";
import { HighResConstruction } from "@/features/analyze/components/highres-construction";
import { CandidateReviewActions } from "@/features/analyze/components/candidate-review-actions";
import { analysisApi, apiFailureMessage, imageryApi, investigationApi, projectApi, semanticApi, type AreaOfInterest, type CandidateRecord, type DecisionPolicyRecord, type GeoJSONGeometry, type JobRecord, type SceneRecord, type SemanticHit } from "@/lib/api/domain";
import { ApiError } from "@/lib/api/client";
import { env } from "@/lib/config/env";
import { INVESTIGATION_STATUS } from "@/features/overview/components/investigation-status";

function AnalyzeWorkspace() {
  const { query: contextQuery, investigation, record, setInvestigationRecord, investigationMissing, back } = useAnalysisContext();
  const [query, setQuery] = React.useState(contextQuery);
  const [scenes, setScenes] = React.useState<SceneRecord[]>([]);
  const [scenesLoading, setScenesLoading] = React.useState(false);
  const [beforeId, setBeforeId] = React.useState("");
  const [afterId, setAfterId] = React.useState("");
  const [job, setJob] = React.useState<JobRecord | null>(null);
  const [searchJob, setSearchJob] = React.useState<JobRecord | null>(null);
  const [searchSubmitting, setSearchSubmitting] = React.useState(false);
  const [searchRunId, setSearchRunId] = React.useState<string | null>(null);
  const [semanticHits, setSemanticHits] = React.useState<SemanticHit[]>([]);
  const [indexJobs, setIndexJobs] = React.useState<{ sceneId: string; job: JobRecord }[]>([]);
  const [indexCounts, setIndexCounts] = React.useState<Record<string, number>>({});
  const [runId, setRunId] = React.useState<string | null>(null);
  const [candidates, setCandidates] = React.useState<CandidateRecord[]>([]);
  const [selectedCandidate, setSelectedCandidate] = React.useState<string | null>(null);
  const [submitting, setSubmitting] = React.useState(false);
  const [coord, setCoord] = React.useState<{ lat: number; lon: number } | null>(null);
  const [tool, setTool] = React.useState<MapTool>("pan");
  const [scale, setScale] = React.useState<MapScale | null>(null);
  const [displayDate, setDisplayDate] = React.useState<"before" | "after">("after");
  const [selectedSimilar, setSelectedSimilar] = React.useState<string | null>(null);
  const [resultTab, setResultTab] = React.useState("locations");
  const [savingAoi, setSavingAoi] = React.useState(false);
  const [aoi, setAoi] = React.useState<AreaOfInterest | null>(null);
  const [policies, setPolicies] = React.useState<DecisionPolicyRecord[]>([]);
  const [policyVersion, setPolicyVersion] = React.useState("");
  const [bundleId, setBundleId] = React.useState<string | null>(null);
  const [bundleStatus, setBundleStatus] = React.useState<string | null>(null);
  const constructionQuery = /\b(new construction|new buildings?|new houses?|new shelters?)\b/i.test(query);

  const mapCandidates = React.useMemo(() => candidates.map((candidate, index) => ({ id: candidate.id, geometry: candidate.geometry, label: `Candidate ${index + 1} · ${candidate.predicted_type ?? (candidate.change_type === "unknown" ? "unclassified change" : candidate.change_type)}` })), [candidates]);
  const mapSimilar = React.useMemo(() => semanticHits.map((hit, index) => ({ id: hit.embedding_id, geometry: hit.footprint, label: `Similar site ${index + 1} · similarity ${hit.similarity.toFixed(3)}` })), [semanticHits]);
  const displayedSceneId = displayDate === "before" ? beforeId : afterId;
  const displayedScene = scenes.find((scene) => scene.id === displayedSceneId);
  const selectCandidate = (id: string) => { setSelectedCandidate(id); setSelectedSimilar(null); setResultTab("evidence"); };
  const selectSimilar = (id: string) => {
    const hit = semanticHits.find((item) => item.embedding_id === id);
    if (!hit) return;
    setSelectedSimilar(id); setSelectedCandidate(null); setAfterId(hit.scene_id); setDisplayDate("after"); setResultTab("similar");
  };

  React.useEffect(() => { void analysisApi.policies().then(setPolicies).catch(() => setPolicies([])); }, []);
  React.useEffect(() => {
    if (!bundleId || bundleStatus === "completed" || bundleStatus === "failed") return;
    const timer = window.setInterval(() => { void analysisApi.exportStatus(bundleId).then((item) => setBundleStatus(item.status)).catch(() => setBundleStatus("failed")); }, 2000);
    return () => window.clearInterval(timer);
  }, [bundleId, bundleStatus]);

  React.useEffect(() => { setQuery(contextQuery); }, [contextQuery]);
  React.useEffect(() => {
    if (!record?.project_id || !record.aoi_id) { setAoi(null); return; }
    let active = true;
    projectApi.aois(record.project_id).then((items) => {
      if (active) setAoi(items.find((item) => item.id === record.aoi_id) ?? null);
    }).catch(() => { if (active) setAoi(null); });
    return () => { active = false; };
  }, [record?.project_id, record?.aoi_id]);

  React.useEffect(() => {
    setScenes([]); setBeforeId(""); setAfterId("");
    if (!record || !aoi) { setScenesLoading(false); return; }
    setScenesLoading(true);
    let active = true;
    imageryApi.scenes(record.project_id, aoi.id).then((items) => {
      if (!active) return;
      setScenes(items);
      setAfterId(items[0]?.id ?? "");
      setBeforeId(items[1]?.id ?? "");
    }).catch(() => { if (active) setScenes([]); }).finally(() => { if (active) setScenesLoading(false); });
    return () => { active = false; };
  }, [record, aoi]);

  React.useEffect(() => {
    setCandidates([]); setSemanticHits([]); setSelectedCandidate(null); setSelectedSimilar(null); setRunId(null);
    if (!record) return;
    let active = true;
    analysisApi.runs(record.id).then(async (runs) => {
      const latest = runs.find((run) => run.status === "completed");
      if (active && latest) {
        const results = await analysisApi.candidates(latest.id);
        if (active) { setRunId(latest.id); setCandidates(results); }
      }
    }).catch(() => {});
    return () => { active = false; };
  }, [record]);

  React.useEffect(() => {
    if (!job || !["queued", "running"].includes(job.state)) return;
    const timer = window.setInterval(() => {
      void analysisApi.jobs(job.id).then(async (next) => {
        setJob(next);
        if (next.state === "completed" && next.stage !== "insufficient_evidence" && runId) setCandidates(await analysisApi.candidates(runId, searchJob?.state === "completed" ? searchRunId ?? undefined : undefined));
      }).catch(() => {});
    }, 2000);
    return () => window.clearInterval(timer);
  }, [job, runId, searchJob?.state, searchRunId]);

  React.useEffect(() => {
    if (!searchJob || !["queued", "running"].includes(searchJob.state)) return;
    const timer = window.setInterval(() => {
      void analysisApi.jobs(searchJob.id).then(async (next) => {
        setSearchJob(next);
        if (next.state === "completed" && searchRunId) {
          setSemanticHits((await semanticApi.result(searchRunId)).results ?? []);
          if (runId) setCandidates(await analysisApi.candidates(runId, searchRunId));
        }
        if (next.state === "failed") toast({ title: "Search failed", description: next.error ?? "Check the local model worker." });
      }).catch(() => {});
    }, 2000);
    return () => window.clearInterval(timer);
  }, [searchJob, searchRunId, runId]);

  React.useEffect(() => {
    if (!indexJobs.some(({ job }) => ["queued", "running"].includes(job.state))) return;
    const timer = window.setInterval(() => {
      void Promise.all(indexJobs.map(async ({ sceneId, job }) => ({ sceneId, job: ["queued", "running"].includes(job.state) ? await analysisApi.jobs(job.id) : job }))).then(async (next) => {
        setIndexJobs(next);
        const statuses = await Promise.all(next.map(({ sceneId }) => semanticApi.status(sceneId)));
        setIndexCounts((previous) => ({ ...previous, ...Object.fromEntries(statuses.map((status) => [status.scene_id, status.indexed_tiles])) }));
        next.filter(({ job }) => job.state === "failed").forEach(({ job }) => toast({ title: "Indexing failed", description: job.error ?? "Check the local model worker." }));
      }).catch(() => {});
    }, 2000);
    return () => window.clearInterval(timer);
  }, [indexJobs]);

  const runAnalysis = async () => {
    if (!record || !aoi || !beforeId || !afterId) return;
    setSubmitting(true);
    try {
      const created = await analysisApi.create(record.id, beforeId, afterId, query, policyVersion || undefined);
      setRunId(created.analysis_id);
      setCandidates([]);
      setJob(await analysisApi.jobs(created.job_id));
    } catch (error) {
      toast({ title: "Could not start analysis", description: error instanceof Error ? error.message : "Check scenes and try again." });
    } finally { setSubmitting(false); }
  };

  const indexSelectedScenes = async () => {
    const ids = [...new Set([beforeId, afterId].filter(Boolean))];
    if (!ids.length) return;
    try {
      const statuses = await Promise.all(ids.map((id) => semanticApi.status(id)));
      setIndexCounts((previous) => ({ ...previous, ...Object.fromEntries(statuses.map((status) => [status.scene_id, status.indexed_tiles])) }));
      const needed = statuses.filter((status) => status.indexed_tiles === 0);
      if (!needed.length) return toast({ title: "Imagery already indexed", description: "You can search the selected scenes now." });
      const jobs = await Promise.all(needed.map(async (status) => {
        const created = await semanticApi.index(status.scene_id);
        return { sceneId: status.scene_id, job: await analysisApi.jobs(created.job_id) };
      }));
      setIndexJobs(jobs);
    } catch (error) { toast({ title: "Could not start indexing", description: error instanceof Error ? error.message : "Try again." }); }
  };

  const searchImagery = async () => {
    if (!record || !aoi || scenes.length === 0 || query.trim().length < 3 || searchSubmitting) return;
    setSearchSubmitting(true);
    try {
      const selected = scenes.filter((scene) => scene.id === beforeId || scene.id === afterId).map((scene) => scene.acquisition_time).sort();
      const created = await semanticApi.search(record.id, query.trim(), selected[0], selected[selected.length - 1]);
      setSemanticHits([]);
      setSearchRunId(created.search_id);
      setSearchJob(await analysisApi.jobs(created.job_id));
    } catch (error) {
      const reason = error instanceof ApiError ? apiFailureMessage(error.detail) : null;
      toast({ title: "Could not start search", description: reason ?? (error instanceof Error ? error.message : "Index imagery and try again.") });
    } finally { setSearchSubmitting(false); }
  };

  const review = async (candidate: CandidateRecord, decision: "confirm" | "reject" | "needs_more_info", reason: string, correctedType?: string): Promise<boolean> => {
    try {
      await analysisApi.review(candidate.id, decision, candidate.revision, reason, correctedType);
      if (runId) setCandidates(await analysisApi.candidates(runId, searchJob?.state === "completed" ? searchRunId ?? undefined : undefined));
      toast({ title: "Review saved", description: `Candidate ${candidate.id.slice(0, 8)}: ${decision.replaceAll("_", " ")}.`, tone: "success" });
      return true;
    } catch (error) {
      toast({ title: "Review failed", description: error instanceof ApiError ? (apiFailureMessage(error.detail) ?? error.message) : error instanceof Error ? error.message : "Try again.", tone: "danger" });
      return false;
    }
  };

  const createBundle = async () => {
    if (!runId) return;
    try {
      const created = await analysisApi.createExport(runId);
      setBundleId(created.export_id);
      setBundleStatus(created.status);
    } catch (error) { toast({ title: "Export failed", description: error instanceof Error ? error.message : "Try again." }); }
  };

  React.useEffect(() => {
    if (investigationMissing) {
      toast({
        title: "Investigation not found",
        description: "It may have been removed. Showing a blank analysis instead.",
      });
    }
  }, [investigationMissing]);

  const pick = (t: MapTool) => {
    if (savingAoi) return;
    if (t === "draw" && !record) return toast({ title: "Create an investigation first", description: "Open Projects to save a map area with your investigation." });
    setTool(t);
  };

  const saveDrawnAoi = async (geometry: GeoJSONGeometry) => {
    if (!record?.project_id) throw new Error("Open an investigation before saving an area.");
    setSavingAoi(true);
    try {
      const created = await projectApi.createAoi(record.project_id, `${record.name} area`, geometry);
      const updated = await investigationApi.update(record.id, { aoi_id: created.id });
      setInvestigationRecord(updated);
      setAoi(created);
      setCandidates([]); setSemanticHits([]); setSelectedCandidate(null); setSelectedSimilar(null);
      setRunId(null); setJob(null); setSearchJob(null); setSearchRunId(null);
      setTool("pan");
      toast({ title: "Area saved", description: `${created.area_km2.toFixed(2)} km² added to this investigation.` });
    } catch (error) {
      toast({ title: "Area could not be saved", description: error instanceof Error ? error.message : "Check the boundary and try again." });
      throw error;
    } finally { setSavingAoi(false); }
  };

  const removeSavedAoi = async () => {
    if (!record || !aoi) return;
    setSavingAoi(true);
    try {
      const updated = await investigationApi.update(record.id, { aoi_id: null });
      setInvestigationRecord(updated);
      setAoi(null);
      setCandidates([]); setSemanticHits([]); setSelectedCandidate(null); setSelectedSimilar(null);
      setRunId(null); setJob(null); setSearchJob(null); setSearchRunId(null);
      setTool("pan");
      toast({ title: "Area removed", description: "The polygon is no longer linked to this investigation." });
    } catch (error) {
      toast({ title: "Area could not be removed", description: error instanceof Error ? error.message : "Try again." });
    } finally { setSavingAoi(false); }
  };

  const toolbar = (
    <div className="surface-float flex items-center gap-0.5 rounded-panel p-1" role="toolbar" aria-label="Map tools">
      <IconButton label="Pan" disabled={savingAoi} aria-pressed={tool === "pan"} onClick={() => pick("pan")}><Hand /></IconButton>
      <IconButton label="Draw area" disabled={savingAoi} aria-pressed={tool === "draw"} onClick={() => pick("draw")}><Pentagon /></IconButton>
      <IconButton label="Measure" disabled={savingAoi} aria-pressed={tool === "measure"} onClick={() => pick("measure")}><Ruler /></IconButton>
      <Divider orientation="vertical" className="mx-1 h-5" />
      <IconButton label="Layers" disabled={savingAoi} aria-pressed={tool === "layers"} onClick={() => pick(tool === "layers" ? "pan" : "layers")}><Layers /></IconButton>
    </div>
  );

  const left = (
    <Panel floating className="lg:max-h-full">
      <PanelHeader title="Query" meta="What are you looking for?" />
      <PanelBody className="flex flex-col gap-4">
        {investigation && (
          <div className="flex items-center gap-2 rounded-control border border-line-strong bg-well px-3 py-2 text-meta text-ink2">
            {back && (
              <Tooltip content={`Back to ${back.label}`}>
                <Link href={back.href} className="focus-ring -ml-1 flex shrink-0 items-center rounded-control p-1 text-ink3 transition-colors hover:text-ink">
                  <ArrowLeft aria-hidden className="size-3.5" />
                  <span className="sr-only">Back to {back.label}</span>
                </Link>
              </Tooltip>
            )}
            <span className="min-w-0 flex-1 truncate">
              <span className="text-ink3">Investigation: </span>
              <span className="text-ink">{investigation.name}</span>
            </span>
            <Badge tone="neutral" className="shrink-0">{INVESTIGATION_STATUS[investigation.status].label}</Badge>
          </div>
        )}
        {investigationMissing && (
          <div className="rounded-control border border-dashed border-line-strong px-3 py-2 text-meta text-ink3">
            That investigation is no longer available — continuing with a blank analysis.
          </div>
        )}
        <SearchInput label="Describe what to find" placeholder="e.g. new construction near the port" value={query} onValueChange={setQuery} />
        {constructionQuery && <details className="rounded-control border border-line-strong bg-well/70 text-meta">
          <summary className="cursor-pointer px-3 py-2 font-medium text-ink">New structures · high-resolution image pairs</summary>
          {record ? <HighResConstruction investigationId={record.id} /> : <p className="p-3 text-ink3">Open or save an investigation to add a before/after high-resolution image pair.</p>}
        </details>}
        <div className="grid grid-cols-2 gap-3">
          <Field label="Before" htmlFor="before-scene">
            <Select id="before-scene" value={beforeId} onValueChange={setBeforeId} options={scenes.map((scene) => ({ value: scene.id, label: new Date(scene.acquisition_time).toISOString().slice(0, 10) }))} placeholder="Choose scene" />
          </Field>
          <Field label="After" htmlFor="after-scene">
            <Select id="after-scene" value={afterId} onValueChange={setAfterId} options={scenes.map((scene) => ({ value: scene.id, label: new Date(scene.acquisition_time).toISOString().slice(0, 10) }))} placeholder="Choose scene" />
          </Field>
        </div>
        <Field label="Show on map" htmlFor="map-date">
          <Select id="map-date" value={displayDate} onValueChange={(value) => setDisplayDate(value as "before" | "after")} options={[{ value: "before", label: "Before imagery" }, { value: "after", label: "After imagery" }]} />
        </Field>
        <Field label="Analysis method" htmlFor="analysis-policy">
          <Select id="analysis-policy" value={policyVersion || "baseline"} onValueChange={(value) => setPolicyVersion(value === "baseline" ? "" : value)} options={[{ value: "baseline", label: "Spectral baseline · experimental" }, ...policies.map((policy) => ({ value: policy.version, label: `${policy.version} · ${policy.status}` }))]} />
        </Field>
        <p className="text-meta text-ink3">{policies.length === 0 ? "No trained change classifier is registered in this V1 database. Spectral analysis finds changed areas but cannot assign a change class; an analyst can classify them in the Changes tab." : "Sentinel-2 analysis shows experimental change candidates. Select a registered model policy for automatic class predictions. Visual search ranks similarity only."} Confirm new buildings with the high-resolution pair workflow above.</p>
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" onClick={() => void indexSelectedScenes()} disabled={!beforeId && !afterId || indexJobs.some(({ job }) => ["queued", "running"].includes(job.state))}>Index selected scenes</Button>
          <Button size="sm" variant="primary" onClick={() => void searchImagery()} loading={searchSubmitting} disabled={!aoi || scenesLoading || scenes.length === 0 || query.trim().length < 3 || searchSubmitting || searchJob?.state === "queued" || searchJob?.state === "running"}>{constructionQuery ? "Find visual matches" : "Search imagery"}</Button>
        </div>
        <p className="text-meta text-ink3">Indexed tiles: {[...new Set([beforeId, afterId].filter(Boolean))].map((id) => indexCounts[id] ?? 0).reduce((sum, count) => sum + count, 0)} · Search: {searchJob?.stage.replaceAll("_", " ") ?? "idle"}</p>
        <div className="flex items-center gap-3 rounded-control border border-dashed border-line-strong px-3 py-3 text-meta text-ink3">
          <MapPinned aria-hidden className="size-4 shrink-0" />
          <span>{aoi ? scenesLoading ? "Checking available imagery…" : scenes.length === 0 ? "No imagery covers this saved area. Draw a different area to search." : `${aoi.name} · ${aoi.area_km2.toFixed(2)} km²` : "No area of interest. Draw one on the map to scope the analysis."}</span>
        </div>
      </PanelBody>
      <PanelFooter>
        <span className="text-meta text-ink3">{job ? `${job.stage.replaceAll("_", " ")} · ${Math.round(job.progress * 100)}%` : scenes.length < 2 ? "Two scenes required" : "Experimental baseline"}</span>
        <Button variant="primary" onClick={() => void runAnalysis()} disabled={!aoi || !beforeId || !afterId || beforeId === afterId || job?.state === "running" || job?.state === "queued"} loading={submitting}>{constructionQuery ? "Run spectral analysis" : "Run analysis"}</Button>
      </PanelFooter>
    </Panel>
  );

  const right = (
    <Panel floating className="lg:max-h-full">
      <Tabs value={resultTab} onValueChange={setResultTab} className="flex min-h-0 flex-1 flex-col">
        <TabsList>
          <TabsTrigger value="locations" count={candidates.length}>{constructionQuery ? "Change areas" : "Locations"}</TabsTrigger>
          <TabsTrigger value="similar" count={semanticHits.length}>Visual matches</TabsTrigger>
          <TabsTrigger value="changes" count={candidates.length}>Changes</TabsTrigger>
          <TabsTrigger value="evidence">Evidence</TabsTrigger>
        </TabsList>
        {constructionQuery && candidates.length > 0 && <p className="border-b border-line-strong px-3 py-2 text-meta text-ink2">These {candidates.length} Sentinel-2 change areas are experimental, unverified results from scene analysis. They are not confirmed new buildings. Use a high-resolution before/after pair to review new structures.</p>}
        <TabsContent value="locations" className="min-h-0 flex-1 overflow-y-auto">
          {candidates.length ? <div className="space-y-2 p-3">{candidates.map((candidate, index) => <button key={candidate.id} type="button" onClick={() => selectCandidate(candidate.id)} className={`focus-ring w-full rounded-control border p-3 text-left text-meta ${candidate.id === selectedCandidate ? "border-accent text-ink" : "border-line-strong text-ink2"}`}>#{index + 1} · {candidate.predicted_type ?? candidate.change_type} · {candidate.decision_bucket ?? "experimental"} · {Math.round(candidate.area_m2)} m²{candidate.semantic_similarity != null ? ` · semantic ${candidate.semantic_similarity.toFixed(3)}` : ""} · analyst: {candidate.review_status}</button>)}</div> : <EmptyState title="No locations yet" description="Run analysis on two ingested scenes to generate experimental change candidates." />}
        </TabsContent>
        <TabsContent value="similar" className="min-h-0 flex-1 overflow-y-auto">
          {semanticHits.length ? <div className="space-y-2 p-3">{semanticHits.map((hit, index) => <button key={hit.embedding_id} type="button" onClick={() => selectSimilar(hit.embedding_id)} className="focus-ring w-full rounded-control border border-line-strong p-3 text-left text-meta text-ink2">#{index + 1} · {new Date(hit.acquisition_time).toISOString().slice(0, 10)} · similarity {hit.similarity.toFixed(3)}<br /><span className="text-ink3">{hit.source_id} · quality {Math.round(hit.quality_fraction * 100)}%</span></button>)}</div> : <EmptyState title="No similar sites yet" description="Index selected scenes, then search with a description." />}
        </TabsContent>
        <TabsContent value="changes" className="min-h-0 flex-1 overflow-y-auto">
          {candidates.length ? <div className="space-y-3 p-3">{candidates.map((candidate) => <div key={candidate.id} className="rounded-control border border-line-strong p-3"><p className="text-label text-ink">Candidate {candidate.id.slice(0, 8)} · model class: {candidate.predicted_type ?? "not classified"} · {candidate.decision_bucket ?? "experimental"}</p><p className="mt-1 text-meta text-ink3">Analyst class: {candidate.change_type} · review: {candidate.review_status} · change index {candidate.change_score.toFixed(2)} · {Math.round(candidate.area_m2)} m²</p>{candidate.class_probabilities && <p className="mt-1 text-meta text-ink3">Class scores: {Object.entries(candidate.class_probabilities).map(([name, value]) => `${name} ${(value * 100).toFixed(0)}%`).join(" · ")}</p>}<p className="mt-1 text-meta text-ink3">Earliest supported image: {candidate.earliest_supported_at ? new Date(candidate.earliest_supported_at).toISOString().slice(0, 10) : "not established"} · observed, not event date</p><CandidateReviewActions candidate={candidate} onReview={review} /></div>)}</div> : <EmptyState title="No changes detected" description="Run an analysis to compare acquisitions and list what changed." />}
        </TabsContent>
        <TabsContent value="evidence" className="min-h-0 flex-1 overflow-y-auto">
          {record && aoi && beforeId && afterId ? <div className="grid grid-cols-2 gap-2 p-4">{[["Before", beforeId], ["After", afterId]].map(([label, id]) => <div key={id}><p className="mb-1 text-meta text-ink2">{label}</p><Image unoptimized width={512} height={512} src={imageryApi.previewUrl(id, record.project_id, aoi.id)} alt={`${label} Sentinel-2 acquisition over the AOI`} className="aspect-square w-full rounded-control border border-line object-cover" /></div>)}{runId && <div className="col-span-2"><p className="mb-1 text-meta text-ink2">Aligned change mask</p><Image unoptimized width={512} height={512} src={`${env.apiBaseUrl}/api/v1/analyses/${runId}/mask-preview.png`} alt="Change mask aligned with the before and after imagery" className="aspect-square w-full rounded-control border border-line bg-well object-contain" /></div>}</div> : <EmptyState title="No evidence selected" description="Draw an AOI and choose two scenes to compare." />}
          {selectedCandidate && (() => { const item = candidates.find((candidate) => candidate.id === selectedCandidate); return item ? <div className="space-y-2 px-4 pb-4 text-meta text-ink2"><p>Selected site {item.id.slice(0, 8)} · model {item.predicted_type ?? "baseline"} · analyst {item.change_type}</p><div className="grid grid-cols-3 gap-1">{["before", "after", "mask"].map((layer) => <div key={layer}><p>{layer}</p><Image unoptimized width={512} height={512} src={`${env.apiBaseUrl}/api/v1/candidates/${item.id}/evidence.png?layer=${layer}`} alt={`${layer} imagery for selected candidate`} className="aspect-square w-full rounded-control border border-line object-cover" /></div>)}</div><p>Local quality: {item.prediction_evidence?.local_quality_fraction != null ? `${(Number(item.prediction_evidence.local_quality_fraction) * 100).toFixed(1)}% valid` : "see provenance"} · policy {item.policy_version ?? "none"} · model {item.model_version ?? "spectral baseline"}</p><p>Exclusions: {item.prediction_evidence?.quality_excluded ? "image quality" : "none from quality"}{item.prediction_evidence?.temporal_excluded ? " · temporal support missing" : ""}</p><p>Observations: {(item.observation_evidence ?? []).map((entry) => `${new Date(entry.acquisition_time).toISOString().slice(0, 10)} ${entry.supported ? "supported" : entry.unavailable ? "unavailable" : "unsupported"}`).join(" · ") || "none"}</p></div> : null; })()}
          {runId && <div className="space-y-2 px-4 pb-4 text-meta"><a className="text-accent underline" href={`${env.apiBaseUrl}/api/v1/analyses/${runId}/provenance`} target="_blank" rel="noreferrer">View provenance</a><br /><a className="text-accent underline" href={`${env.apiBaseUrl}/api/v1/analyses/${runId}/export.geojson`}>Download GeoJSON</a><br /><a className="text-accent underline" href={`${env.apiBaseUrl}/api/v1/analyses/${runId}/change-mask`}>Download change mask</a><br /><Button size="sm" onClick={() => void createBundle()} disabled={bundleStatus === "queued" || bundleStatus === "running"}>Prepare evidence bundle</Button>{bundleId && <p>{bundleStatus === "completed" ? <a className="text-accent underline" href={`${env.apiBaseUrl}/api/v1/exports/${bundleId}/download`}>Download COG, GeoJSON, PDF and provenance</a> : `Bundle: ${bundleStatus}`}</p>}</div>}
        </TabsContent>
      </Tabs>
    </Panel>
  );

  const hud = (
    <div className="flex items-end gap-3">
      <CoordinateReadout lat={coord?.lat} lon={coord?.lon} />
      {scale && <ScaleBar label={scale.label} width={scale.width} />}
    </div>
  );

  const legend = (
    <div className="surface-float flex items-center gap-4 rounded-control px-3 py-2 text-meta text-ink2" aria-label="Map legend">
      <LegendItem swatch="border border-accent bg-accent/15" label="Area of interest" />
      <LegendItem swatch="border border-accent/50" label="Scene footprint" />
      <LegendItem swatch="bg-[#f4bc64]" label={constructionQuery ? "Unverified changes" : "Candidates"} />
      <LegendItem swatch="bg-[#c991f0]" label="Similar sites" />
    </div>
  );

  return (
    <>
      <h1 className="sr-only">Analyze</h1>
      <Workspace
      canvas={<MapSurface onCoordinate={setCoord} onScale={setScale} tool={tool} onToolChange={pick} aoi={aoi?.geometry} sceneId={displayedSceneId || null} sceneFootprint={displayedScene?.footprint} candidates={mapCandidates} similarSites={mapSimilar} selectedCandidateId={selectedCandidate} selectedSimilarId={selectedSimilar} onCandidateSelect={selectCandidate} onSimilarSelect={selectSimilar} onDrawComplete={saveDrawnAoi} onRemoveAoi={removeSavedAoi} />}
      toolbar={toolbar}
      left={left}
      right={right}
      hud={hud}
      legend={legend}
      dock={<Timeline scenes={scenes} beforeId={beforeId} afterId={afterId} />}
    />
    </>
  );
}

function LegendItem({ swatch, label }: { swatch: string; label: string }) {
  return (
    <span className="flex items-center gap-2">
      <span aria-hidden className={`size-2.5 rounded-[2px] ${swatch}`} />
      {label}
    </span>
  );
}

function Timeline({ scenes, beforeId, afterId }: { scenes: SceneRecord[]; beforeId: string; afterId: string }) {
  const ordered = [...scenes].sort((left, right) => left.acquisition_time.localeCompare(right.acquisition_time));
  const start = ordered.length ? Date.parse(ordered[0].acquisition_time) : 0;
  const end = ordered.length ? Date.parse(ordered[ordered.length - 1].acquisition_time) : 0;
  const label = (timestamp: number) => new Date(timestamp).toISOString().slice(0, 10);
  return (
    <Panel floating>
      <PanelHeader title="Timeline" meta={ordered.length ? `${ordered.length} local Sentinel-2 acquisitions` : "No acquisitions intersect this area"} className="h-10" />
      <div className="px-4 pb-3 pt-4">
        {ordered.length ? <>
          <div className="relative mx-2 h-7 border-b border-line-strong" aria-label="Acquisition timeline">
            {ordered.map((scene) => <span key={scene.id} title={`${label(Date.parse(scene.acquisition_time))}${scene.id === beforeId ? " · before" : scene.id === afterId ? " · after" : ""}`} className={`absolute bottom-0 h-4 w-1 -translate-x-1/2 rounded-sm ${scene.id === beforeId ? "bg-data-before" : scene.id === afterId ? "bg-data-after" : "bg-ink3"}`} style={{ left: `${end === start ? 50 : ((Date.parse(scene.acquisition_time) - start) / (end - start)) * 100}%` }} />)}
          </div>
          <div className="mt-2 flex justify-between text-micro text-ink3"><span>{label(start)}</span><span>{label(end)}</span></div>
        </> : <p className="text-meta text-ink3">Ingest imagery for this area to see acquisition dates.</p>}
      </div>
    </Panel>
  );
}

export default function AnalyzePage() {
  return (
    <Suspense fallback={null}>
      <AnalyzeWorkspace />
    </Suspense>
  );
}
