import { test, expect, type Page } from "@playwright/test";

const polygon = (west: number, south: number, size: number) => ({ type: "Polygon", coordinates: [[[west, south], [west + size, south], [west + size, south + size], [west, south + size], [west, south]]] });
const aoi = { id: "area-1", project_id: "project-1", name: "Pilot area", area_km2: 4, geometry: polygon(73.10, 19.04, 0.04) };
const investigation = { id: "inv-1", project_id: "project-1", aoi_id: aoi.id, name: "Map connectivity", query: "new construction", status: "ready", saved: false, created_at: "2026-01-01", updated_at: "2026-01-02" };
const scenes = ["after", "before"].map((id, index) => ({ id, source_id: id, acquisition_time: `2025-0${2-index}-01T00:00:00Z`, crs: "EPSG:32643", footprint: polygon(73, 18.9, 0.3), state: "ready" }));
const candidate = { id: "candidate-1", geometry: polygon(73.112, 19.054, 0.004), area_m2: 1000, change_score: 0.7, change_type: "construction", review_status: "pending", revision: 1 };
const png = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFgAI/ScLbtAAAAABJRU5ErkJggg==", "base64");

async function setup(page: Page, options: { rejectSave?: boolean; failTiles?: boolean; failSatellite?: boolean; withoutAoi?: boolean; noScenes?: boolean; rejectSearch?: boolean } = {}) {
  const errors: string[] = [];
  const saves: unknown[] = [];
  let linkedAoiId: string | null = options.withoutAoi ? null : aoi.id;
  let savedAoi: typeof aoi | null = null;
  let jobPolls = 0;
  page.on("pageerror", (error) => errors.push(error.message));
  await page.route("https://server.arcgisonline.com/**", (route) => options.failSatellite ? route.fulfill({ status: 503 }) : route.fulfill({ contentType: "image/png", body: png }));
  await page.route("**/local-api/api/v1/**", async (route) => {
    const req = route.request(); const path = new URL(req.url()).pathname.replace("/local-api/api/v1", "");
    const json = (data: unknown, status = 200) => route.fulfill({ json: data, status });
    if (path.endsWith(".png")) return options.failTiles && path.includes("/tiles/") ? json({}, 503) : route.fulfill({ contentType: "image/png", body: png });
    if (path === "/auth/me") return json({ id: "user-1", email: "map@example.org" });
    if (path === "/health") return json({ status: "ok", database: "ok", redis: "ok" });
    if (path === "/investigations/inv-1" && req.method() === "PATCH") {
      linkedAoiId = req.postDataJSON().aoi_id;
      return json({ ...investigation, aoi_id: linkedAoiId, status: linkedAoiId ? "ready" : "draft" });
    }
    if (path === "/investigations/inv-1") return json({ ...investigation, aoi_id: linkedAoiId, status: linkedAoiId ? "ready" : "draft" });
    if (path === "/projects/project-1/aois" && req.method() === "POST") {
      saves.push(req.postDataJSON());
      if (options.rejectSave) { options.rejectSave = false; return json({ error: { code: "validation_error", message: "AOI is outside the current Maharashtra pilot region." } }, 422); }
      savedAoi = { ...aoi, id: "area-2", geometry: req.postDataJSON().geometry };
      return json(savedAoi);
    }
    if (path === "/projects/project-1/aois") return json(savedAoi ? [aoi, savedAoi] : [aoi]);
    if (path === "/scenes") return json(options.noScenes ? [] : scenes);
    if (path === "/investigations/inv-1/analyses") return json([{ id: "run-1", status: "completed" }]);
    if (path === "/analyses/run-1/candidates") return json([candidate]);
    if (path === "/searches" && req.method() === "POST") return options.rejectSearch ? json({ error: { code: "validation_error", message: "No indexed imagery intersects this AOI; index a scene first" } }, 422) : json({ search_id: "search-1", job_id: "job-1" });
    if (path === "/jobs/job-1") return json({ id: "job-1", state: jobPolls++ ? "completed" : "running", stage: "searching", progress: 0 });
    if (path === "/searches/search-1") return json({ results: [{ embedding_id: "hit-1", scene_id: "before", source_id: "before", acquisition_time: scenes[1].acquisition_time, footprint: polygon(73.126, 19.058, 0.004), similarity: 0.8, quality_fraction: 0.95 }] });
    return json([]);
  });
  await page.goto("/analyze?inv=inv-1");
  await expect(page.getByRole("button", { name: "Zoom in", exact: true })).toBeEnabled();
  if (!options.failSatellite) await expect(page.locator(".leaflet-satellite-base-pane img.leaflet-tile-loaded").first()).toBeVisible();
  return { errors, saves };
}

async function clickMap(page: Page, x: number, y: number) {
  const bounds = await page.getByLabel("Interactive Leaflet map").boundingBox();
  if (!bounds) throw new Error("Map missing");
  await page.mouse.click(bounds.x + bounds.width / 2 + x, bounds.y + y);
}

test("without an AOI the map opens over India at zoom 5", async ({ page }) => {
  const { errors } = await setup(page, { withoutAoi: true });
  await expect(page.locator(".leaflet-satellite-base-pane img.leaflet-tile-loaded").first()).toHaveAttribute("src", /World_Imagery\/MapServer\/tile\/5\//);
  await expect(page.locator(".leaflet-aoi-pane path")).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("drawing outside the backend pilot is rejected before AOI POST", async ({ page }) => {
  const { errors, saves } = await setup(page, { withoutAoi: true });
  await page.getByRole("button", { name: "Draw area", exact: true }).click();
  await clickMap(page, -80, 400); await clickMap(page, 50, 400); await clickMap(page, 0, 490);
  await page.getByRole("button", { name: "Finish area" }).click();
  await expect(page.locator(".map-controls [role=alert]")).toContainText("outside the current Maharashtra pilot region");
  expect(saves).toHaveLength(0);
  expect(errors).toEqual([]);
});

test("existing AOI fits, satellite tiles have nonzero width, and scene controls work", async ({ page }) => {
  const { errors } = await setup(page);
  const initialTile = page.locator(".leaflet-satellite-base-pane img.leaflet-tile-loaded").first();
  await expect(initialTile).toHaveCSS("width", "256px");
  await expect(initialTile).toHaveCSS("max-width", "none");
  await expect(page.locator(".leaflet-aoi-pane path")).toBeVisible();
  await expect(page.locator(".leaflet-roads-pane canvas")).toHaveCount(0);
  const mapBounds = await page.getByLabel("Interactive Leaflet map").boundingBox();
  if (!mapBounds) throw new Error("Map missing");
  const mapPane = page.locator(".leaflet-map-pane");
  const beforePan = await mapPane.evaluate((element) => getComputedStyle(element).transform);
  await page.mouse.move(mapBounds.x + mapBounds.width / 2, mapBounds.y + 350);
  await page.mouse.down();
  await page.mouse.move(mapBounds.x + mapBounds.width / 2 + 120, mapBounds.y + 350, { steps: 5 });
  await page.mouse.up();
  await expect.poll(() => mapPane.evaluate((element) => getComputedStyle(element).transform)).not.toBe(beforePan);
  await page.getByRole("button", { name: "Fit area" }).click();
  await expect(page.locator(".leaflet-aoi-pane path")).toBeVisible();
  await expect(page.locator(".leaflet-scene-imagery-pane img.leaflet-tile-loaded").first()).toBeVisible();
  const scale = page.locator('[aria-label^="Scale "]');
  const initial = await scale.getAttribute("aria-label");
  await page.getByRole("button", { name: "Zoom in", exact: true }).click();
  await expect(scale).not.toHaveAttribute("aria-label", initial!);
  await page.getByRole("button", { name: "Layers", exact: true }).click();
  await page.getByLabel("Area of interest", { exact: true }).uncheck();
  await expect(page.locator(".leaflet-aoi-pane path")).not.toBeVisible();
  await page.getByLabel("Area of interest", { exact: true }).check();
  await page.getByLabel("Satellite imagery", { exact: true }).uncheck();
  await expect(page.locator(".leaflet-scene-imagery-pane img")).toHaveCount(0);
  await page.getByLabel("Satellite imagery", { exact: true }).check();
  await page.getByLabel("Imagery opacity").fill("0.5");
  await expect(page.locator(".leaflet-scene-imagery-pane .leaflet-layer")).toHaveCSS("opacity", "0.5");
  await page.getByRole("button", { name: "Close layers" }).click();
  await page.locator("#map-date").click();
  await page.getByRole("option", { name: "Before imagery" }).click();
  await expect(page.locator('.leaflet-scene-imagery-pane img').first()).toHaveAttribute("src", /scenes\/before\/tiles/);
  await page.getByRole("button", { name: "India", exact: true }).click();
  await expect(page.locator(".leaflet-satellite-base-pane img.leaflet-tile-loaded").first()).toHaveAttribute("src", /World_Imagery\/MapServer\/tile\/5\//);
  for (const width of [1366, 1024]) {
    await page.setViewportSize({ width, height: 768 });
    await expect(page.getByLabel("Interactive Leaflet map")).toBeVisible();
    await expect(page.locator(".leaflet-satellite-base-pane img.leaflet-tile-loaded").first()).toBeVisible();
  }
  await page.screenshot({ path: "test-results/leaflet-desktop.png", fullPage: true });
  expect(errors).toEqual([]);
});

test("drawing preserves rejected vertices, retries backend save, and exits after success", async ({ page }) => {
  const { errors, saves } = await setup(page, { rejectSave: true });
  await page.getByRole("button", { name: "Fit area" }).click();
  await page.getByRole("button", { name: "Draw area", exact: true }).click();
  await expect(page.getByRole("button", { name: "Finish area" })).toBeDisabled();
  await clickMap(page, -70, 360); await clickMap(page, 50, 370); await clickMap(page, 10, 440);
  await expect(page.getByText("3 points", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Undo", exact: true }).click();
  await expect(page.getByRole("button", { name: "Finish area" })).toBeDisabled();
  await clickMap(page, 10, 440);
  await page.getByRole("button", { name: "Finish area" }).click();
  await expect(page.locator(".map-controls [role=alert]")).toContainText("outside the current Maharashtra pilot region");
  await expect(page.getByText("3 points", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Finish area" }).click();
  await expect(page.getByRole("button", { name: "Pan", exact: true })).toHaveAttribute("aria-pressed", "true");
  expect(saves).toHaveLength(2);
  const geometry = (saves[1] as { geometry: { coordinates: number[][][] } }).geometry;
  expect(geometry.coordinates[0][0]).toEqual(geometry.coordinates[0].at(-1));
  expect(geometry.coordinates[0][0][0]).toBeGreaterThan(72);
  expect(geometry.coordinates[0][0][1]).toBeLessThan(20);
  expect(errors).toEqual([]);
});

test("saved polygon can be removed from its investigation and stays gone after reload", async ({ page }) => {
  const { errors } = await setup(page);
  await expect(page.locator(".leaflet-aoi-pane path")).toBeVisible();
  const update = page.waitForRequest((request) => request.url().endsWith("/investigations/inv-1") && request.method() === "PATCH");
  await page.getByRole("button", { name: "Remove area" }).click();
  expect((await update).postDataJSON()).toEqual({ aoi_id: null });
  await expect(page.locator(".leaflet-aoi-pane path")).toHaveCount(0);
  await expect(page.getByText("No area of interest. Draw one on the map to scope the analysis.")).toBeVisible();
  await expect(page.getByText("Investigation: Map connectivity").locator("..")).toContainText("Draft");
  await page.reload();
  await expect(page.locator(".leaflet-aoi-pane path")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Search imagery" })).toBeDisabled();
  expect(errors).toEqual([]);
});

test("measurement and candidate selection connect to the workspace without stale drawings", async ({ page }) => {
  const { errors } = await setup(page);
  await page.getByRole("button", { name: "Fit area" }).click();
  await page.getByRole("button", { name: "Measure", exact: true }).click();
  await clickMap(page, -60, 360); await clickMap(page, 40, 430);
  await expect(page.locator(".map-controls")).toContainText(/2 points · [\d.]+ (m|km)/);
  await page.getByRole("button", { name: "Pan", exact: true }).click();
  await page.getByRole("button", { name: "Measure", exact: true }).click();
  await expect(page.locator(".map-controls")).toContainText("0 points · 0 m");
  await page.getByRole("button", { name: "Pan", exact: true }).click();
  await page.locator(".leaflet-change-candidates-pane path").hover();
  await expect(page.locator(".leaflet-tooltip")).toContainText("Candidate 1");
  await page.locator(".leaflet-change-candidates-pane path").click();
  await expect(page.getByRole("tab", { name: "Evidence", exact: true })).toHaveAttribute("data-state", "active");
  await expect(page.getByText(/Selected site candidat/)).toBeVisible();
  await expect(page.locator(".leaflet-change-candidates-pane path")).toHaveAttribute("stroke", "#ffffff");
  expect(errors).toEqual([]);
});

test("tile errors are visible, and map resizes and remounts on navigation", async ({ page }) => {
  const options = { failTiles: true };
  const { errors } = await setup(page, options);
  await page.getByRole("button", { name: "Fit area" }).click();
  await expect(page.getByRole("button", { name: "Retry imagery" })).toBeVisible();
  options.failTiles = false;
  await page.getByRole("button", { name: "Retry imagery" }).click();
  await expect(page.locator(".leaflet-scene-imagery-pane img.leaflet-tile-loaded").first()).toBeVisible();
  await expect(page.getByRole("button", { name: "Retry imagery" })).not.toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.getByLabel("Interactive Leaflet map")).toBeVisible();
  await page.getByRole("button", { name: "Fit area" }).click();
  await page.screenshot({ path: "test-results/leaflet-mobile.png", fullPage: true });
  await page.goto("/analyze");
  await expect(page.getByRole("button", { name: "Zoom in", exact: true })).toBeEnabled();
  expect(errors).toEqual([]);
});

test("semantic search results connect map selection, scene switching, and the result list", async ({ page }) => {
  const { errors } = await setup(page);
  await page.getByRole("button", { name: "Fit area" }).click();
  await page.getByRole("button", { name: "Search imagery", exact: true }).click();
  await expect(page.locator(".leaflet-similar-sites-pane path")).toBeVisible({ timeout: 15000 });
  await page.locator(".leaflet-similar-sites-pane path").click();
  await expect(page.getByRole("tab", { name: /Similar sites/ })).toHaveAttribute("data-state", "active");
  await expect(page.locator(".leaflet-scene-imagery-pane img").first()).toHaveAttribute("src", /scenes\/before\/tiles/);
  await expect(page.getByRole("tabpanel")).toContainText("similarity 0.800");
  expect(errors).toEqual([]);
});

test("search is disabled when no ready scene covers the saved area", async ({ page }) => {
  const { errors } = await setup(page, { noScenes: true });
  await expect(page.getByText("No imagery covers this saved area. Draw a different area to search.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Search imagery" })).toBeDisabled();
  expect(errors).toEqual([]);
});

test("search shows the backend reason when overlapping imagery is not indexed", async ({ page }) => {
  const { errors } = await setup(page, { rejectSearch: true });
  await page.getByRole("button", { name: "Search imagery" }).click();
  await expect(page.getByText("No indexed imagery intersects this AOI; index a scene first", { exact: true })).toBeVisible();
  expect(errors).toEqual([]);
});

test("satellite tile failure stays within the map and can retry", async ({ page }) => {
  const options = { failSatellite: true };
  const { errors } = await setup(page, options);
  await expect(page.getByRole("button", { name: "Retry satellite map" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Query" })).toBeVisible();
  options.failSatellite = false;
  await page.getByRole("button", { name: "Retry satellite map" }).click();
  await expect(page.getByRole("button", { name: "Retry satellite map" })).not.toBeVisible();
  expect(errors).toEqual([]);
});

test("analysis submission keeps the existing investigation, AOI, scene and job contract", async ({ page }) => {
  const { errors } = await setup(page);
  let submitted: Record<string, unknown> | null = null;
  await page.route("**/local-api/api/v1/analyses", (route) => {
    submitted = route.request().postDataJSON();
    return route.fulfill({ json: { analysis_id: "new-run", job_id: "analysis-job", status: "queued" } });
  });
  await page.route("**/local-api/api/v1/jobs/analysis-job", (route) => route.fulfill({ json: { id: "analysis-job", state: "running", stage: "detecting", progress: 0.25 } }));
  await page.getByRole("button", { name: "Run analysis", exact: true }).click();
  await expect(page.getByText(/detecting · 25%/)).toBeVisible();
  expect(submitted).toMatchObject({ investigation_id: "inv-1", before_scene_id: "before", after_scene_id: "after" });
  expect(errors).toEqual([]);
});
