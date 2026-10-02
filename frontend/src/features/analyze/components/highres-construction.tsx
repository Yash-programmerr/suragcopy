"use client";

import * as React from "react";
import Image from "next/image";

import { Button } from "@/components/ui/button";
import { toast } from "@/components/ui/toast";
import { ApiError } from "@/lib/api/client";
import { apiFailureMessage, highresApi, type HighResPair } from "@/lib/api/domain";

export function HighResConstruction({ investigationId }: { investigationId: string }) {
  const [directory, setDirectory] = React.useState("");
  const [name, setName] = React.useState("");
  const [pairs, setPairs] = React.useState<HighResPair[]>([]);
  const [selectedId, setSelectedId] = React.useState("");
  const [focusedId, setFocusedId] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const selected = pairs.find((pair) => pair.id === selectedId);

  const refresh = React.useCallback(async () => {
    const rows = await highresApi.pairs(investigationId);
    setPairs(rows);
    setSelectedId((current) => current || rows[0]?.id || "");
  }, [investigationId]);
  React.useEffect(() => {
    void highresApi.directory(investigationId).then((value) => setDirectory(value.directory)).catch(() => {});
    void refresh().catch(() => {});
  }, [investigationId, refresh]);
  React.useEffect(() => {
    if (!pairs.some((pair) => pair.status === "queued" || pair.status === "running")) return;
    const timer = window.setInterval(() => { void refresh().catch(() => {}); }, 2000);
    return () => window.clearInterval(timer);
  }, [pairs, refresh]);

  const report = (error: unknown) => toast({ title: "Structure detection", description: error instanceof ApiError ? apiFailureMessage(error.detail) ?? error.message : error instanceof Error ? error.message : "Request failed" });
  const register = async () => {
    setBusy(true);
    try {
      const pair = await highresApi.register(investigationId, name.trim());
      setSelectedId(pair.id);
      setName("");
      await refresh();
    } catch (error) { report(error); } finally { setBusy(false); }
  };
  const detect = async () => {
    if (!selected) return;
    setBusy(true);
    try { await highresApi.detect(selected.id); await refresh(); }
    catch (error) { report(error); } finally { setBusy(false); }
  };
  const review = async (candidateId: string, decision: "confirm" | "reject") => {
    if (!selected) return;
    try { const pair = await highresApi.review(selected.id, candidateId, decision); setPairs((rows) => rows.map((row) => row.id === pair.id ? pair : row)); }
    catch (error) { report(error); }
  };

  return <section className="space-y-3 border-t border-line-strong p-4" aria-label="New structure detection">
    <h3 className="text-label text-ink">Detect new structures from high-resolution images</h3>
    <p className="text-meta text-ink3">Put same-view before.png and after.png (or JPG) in a named folder under:</p>
    <p className="break-all rounded-control bg-well p-2 font-mono text-xs text-ink2">{directory || "Loading V1 image directory…"}</p>
    <div className="flex gap-2"><input aria-label="Image pair folder name" value={name} onChange={(event) => setName(event.target.value)} placeholder="pair name, e.g. site-2024-2026" className="min-w-0 flex-1 rounded-control border border-line-strong bg-well px-2 text-meta" /><Button size="sm" onClick={() => void register()} disabled={busy || !name.trim()}>Register pair</Button></div>
    {pairs.length > 0 && <select aria-label="Image pair" value={selectedId} onChange={(event) => setSelectedId(event.target.value)} className="w-full rounded-control border border-line-strong bg-well p-2 text-meta">{pairs.map((pair) => <option key={pair.id} value={pair.id}>{pair.name} · {pair.status}</option>)}</select>}
    {selected && <>
      <div className="flex items-center gap-2"><Button size="sm" variant="primary" onClick={() => void detect()} disabled={busy || selected.status === "running" || selected.status === "queued" || selected.status === "completed"}>Detect new structures</Button><span className="text-meta text-ink3">{selected.status} · {selected.verified_count} verified</span></div>
      {selected.error && <p role="alert" className="text-meta text-danger">{selected.error}</p>}
      <div className="grid grid-cols-3 gap-2">{(["before", "after", "overlay"] as const).filter((kind) => kind !== "overlay" || selected.status === "completed").map((kind) => <div key={kind}><p className="text-meta text-ink3">{kind}</p><Image unoptimized width={512} height={512} alt={`${kind} high-resolution image`} src={highresApi.image(selected.id, kind)} className="w-full rounded-control border border-line-strong" /></div>)}</div>
      {selected.status === "completed" && <><p className="text-meta text-ink3">Model suggestions are unverified. Confirm only after comparing before/after evidence. Boxes use image pixels, not map coordinates.</p>
        {selected.candidates.length === 0 ? <p className="text-meta text-ink3">No new-structure candidates found.</p> : selected.candidates.map((candidate, index) => <div key={candidate.id} className="space-y-2 rounded-control border border-line-strong p-2 text-meta"><div className="flex flex-wrap items-center gap-2"><span>#{index + 1} · pixels {candidate.bbox.join(", ")} · {candidate.review_status}</span><Button size="sm" onClick={() => setFocusedId(focusedId === candidate.id ? "" : candidate.id)}>Inspect</Button><Button size="sm" onClick={() => void review(candidate.id, "confirm")}>Confirm</Button><Button size="sm" onClick={() => void review(candidate.id, "reject")}>Reject</Button></div>{focusedId === candidate.id && <div className="grid grid-cols-2 gap-2">{(["before", "after"] as const).map((kind) => <div key={kind}><p className="text-ink3">{kind}</p><Image unoptimized width={256} height={256} alt={`Candidate ${index + 1} ${kind} crop`} src={highresApi.candidateImage(selected.id, candidate.id, kind)} className="w-full rounded-control border border-line-strong" /></div>)}</div>}</div>)}
        <p className="text-meta text-ink">Verified structures: {selected.candidates.filter((candidate) => candidate.review_status === "confirmed").length}</p></>}
    </>}
  </section>;
}
