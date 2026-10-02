"use client";

import * as React from "react";
import { useRouter } from "next/navigation";

import { PageContainer, PageHeader } from "@/components/shell/page";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { ErrorState } from "@/components/ui/error-state";
import { imageryApi, investigationApi, projectApi, type Project, type StagedScene } from "@/lib/api/domain";
import { analyzeHrefForInvestigation } from "@/lib/analyze-route";

export default function ProjectsPage() {
  const router = useRouter();
  const [projects, setProjects] = React.useState<Project[]>([]);
  const [projectName, setProjectName] = React.useState("");
  const [name, setName] = React.useState("");
  const [query, setQuery] = React.useState("");
  const [selected, setSelected] = React.useState("");
  const [error, setError] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [staged, setStaged] = React.useState<StagedScene[]>([]);

  React.useEffect(() => {
    projectApi.list().then((rows) => { setProjects(rows); if (rows.length) setSelected(rows[0].id); }).catch((cause) => setError(cause instanceof Error ? cause.message : "Could not load projects."));
  }, []);

  React.useEffect(() => {
    const refresh = () => { void imageryApi.staged().then(setStaged).catch(() => {}); };
    refresh();
    const timer = window.setInterval(refresh, 5000);
    return () => window.clearInterval(timer);
  }, []);

  const importScene = async (scene: StagedScene) => {
    setBusy(true); setError("");
    try {
      if (scene.state === "failed" && scene.scene_id) await imageryApi.retry(scene.scene_id);
      else await imageryApi.ingest(scene);
      setStaged(await imageryApi.staged());
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Could not start ingestion."); }
    finally { setBusy(false); }
  };

  const createProject = async (event: React.FormEvent) => {
    event.preventDefault();
    setBusy(true); setError("");
    try {
      const project = await projectApi.create(projectName);
      setProjects((previous) => [project, ...previous]); setSelected(project.id); setProjectName("");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Could not create project."); }
    finally { setBusy(false); }
  };

  const createInvestigation = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!selected) return;
    setBusy(true); setError("");
    try {
      const investigation = await investigationApi.create(selected, name, query);
      router.push(analyzeHrefForInvestigation(investigation.id, "investigations"));
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Could not create investigation."); }
    finally { setBusy(false); }
  };

  return (
    <PageContainer>
      <PageHeader title="Projects" description="Organize areas and investigations before running an analysis." />
      {error && <ErrorState title="Project action failed" detail={error} />}
      <div className="grid gap-5 lg:grid-cols-2">
        <Card className="space-y-5 p-5">
          <h2 className="text-subhead text-ink">Your projects</h2>
          {projects.length ? <ul className="space-y-2">{projects.map((project) => <li key={project.id}><button type="button" onClick={() => setSelected(project.id)} className={`focus-ring w-full rounded-control border px-3 py-2 text-left text-body ${selected === project.id ? "border-accent text-ink" : "border-line-strong text-ink2"}`}>{project.name}</button></li>)}</ul> : <p className="text-body text-ink3">Create your first project.</p>}
          <form onSubmit={createProject} className="flex gap-2">
            <Input aria-label="New project name" placeholder="Project name" maxLength={160} required value={projectName} onChange={(event) => setProjectName(event.target.value)} />
            <Button type="submit" loading={busy}>Create</Button>
          </form>
        </Card>
        <Card className="space-y-5 p-5">
          <h2 className="text-subhead text-ink">New investigation</h2>
          <p className="text-body text-ink2">Create an investigation, then define its area in the map workspace.</p>
          <form onSubmit={createInvestigation} className="space-y-3">
            <Input aria-label="Investigation name" placeholder="Investigation name" maxLength={160} required value={name} onChange={(event) => setName(event.target.value)} />
            <Input aria-label="What to investigate" placeholder="What would you like to find?" maxLength={2000} value={query} onChange={(event) => setQuery(event.target.value)} />
            <Button type="submit" variant="primary" disabled={!selected} loading={busy}>Create investigation</Button>
          </form>
        </Card>
      </div>
      <Card className="mt-5 space-y-4 p-5">
        <h2 className="text-subhead text-ink">Staged Sentinel-2 imagery</h2>
        <p className="text-body text-ink2">Local scenes prepared for offline analysis appear here. Import them into the catalog before choosing dates.</p>
        {staged.length ? <ul className="space-y-2">{staged.map((scene) => <li key={scene.source_id} className="flex flex-wrap items-center justify-between gap-2 rounded-control border border-line-strong px-3 py-2"><div><p className="text-label text-ink">{scene.source_id}</p><p className="text-meta text-ink3">{new Date(scene.acquisition_time).toISOString().slice(0, 10)} · {scene.state}</p></div>{(scene.state === "staged" || scene.state === "failed") && <Button size="sm" loading={busy} onClick={() => void importScene(scene)}>{scene.state === "failed" ? "Retry" : "Import"}</Button>}</li>)}</ul> : <p className="text-meta text-ink3">No imagery staged yet.</p>}
      </Card>
    </PageContainer>
  );
}
