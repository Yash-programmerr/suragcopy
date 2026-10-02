import { test, expect } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { randomUUID } from "node:crypto";
import path from "node:path";

test("live backend: cookie-authenticated tiles and drawn AOI persist after reload", async ({ page }) => {
  test.skip(process.env.RUN_LIVE_MAP_TESTS !== "1", "Requires the local Docker API/database and staged scenes.");
  test.setTimeout(120_000);
  const email = `leaflet-smoke-${randomUUID()}@example.org`;
  const password = randomUUID();
  const database = (script: string) => execFileSync("docker", ["compose", "exec", "-T", "api", "python", "-c", script], { cwd: path.resolve(".."), input: JSON.stringify({ email, password }), encoding: "utf8" });
  database(`import json,sys
from argon2 import PasswordHasher
from app.core.database import get_sync_session_factory
from app.models import User
p=json.load(sys.stdin)
with get_sync_session_factory()() as db:
 db.add(User(email=p['email'],password_hash=PasswordHasher().hash(p['password'])))
 db.commit()`);
  try {
    const api = page.request;
    const login = await api.post("/local-api/api/v1/auth/login", { data: { email, password } });
    expect(login.ok()).toBeTruthy();
    const projectResponse = await api.post("/local-api/api/v1/projects", { data: { name: "Leaflet connectivity smoke" } });
    expect(projectResponse.ok()).toBeTruthy();
    const project = await projectResponse.json();
    const aoiResponse = await api.post(`/local-api/api/v1/projects/${project.id}/aois`, { data: { name: "Leaflet pilot", geometry: { type: "Polygon", coordinates: [[[73.105,19.065],[73.115,19.065],[73.115,19.075],[73.105,19.075],[73.105,19.065]]] } } });
    expect(aoiResponse.ok()).toBeTruthy();
    const aoi = await aoiResponse.json();
    const investigationResponse = await api.post(`/local-api/api/v1/projects/${project.id}/investigations`, { data: { name: "Leaflet live verification", aoi_id: aoi.id, query: "construction" } });
    expect(investigationResponse.ok()).toBeTruthy();
    const investigation = await investigationResponse.json();
    const errors: string[] = [];
    page.on("pageerror", (error) => errors.push(error.message));
    const satellite = page.waitForResponse((response) => response.url().includes("World_Imagery/MapServer/tile/") && response.status() === 200, { timeout: 60000 });
    await page.goto(`/analyze?inv=${investigation.id}`);
    await expect(page.getByRole("button", { name: "Zoom in", exact: true })).toBeEnabled();
    await expect(page.locator(".leaflet-aoi-pane path")).toBeVisible();
    await page.getByRole("button", { name: "India", exact: true }).click();
    expect((await satellite).headers()["content-type"]).toMatch(/image\//);
    await expect(page.locator(".leaflet-satellite-base-pane img.leaflet-tile-loaded").first()).toHaveAttribute("src", /World_Imagery\/MapServer\/tile\/5\//);
    await expect(page.locator(".leaflet-satellite-base-pane img.leaflet-tile-loaded").first()).toHaveCSS("width", "256px");
    await expect(page.locator(".leaflet-satellite-base-pane img.leaflet-tile-loaded").first()).toBeVisible();
    await expect(page.getByText("Loading satellite map…", { exact: true })).not.toBeVisible({ timeout: 60000 });
    await page.screenshot({ path: "test-results/satellite-india-live.png", fullPage: true });
    const tile = page.waitForResponse((response) => response.url().includes("/tiles/") && response.status() === 200, { timeout: 60000 });
    await page.getByRole("button", { name: "Fit area" }).click();
    expect((await tile).headers()["content-type"]).toContain("image/png");
    await expect(page.locator(".leaflet-scene-imagery-pane img.leaflet-tile-loaded").first()).toBeVisible({ timeout: 60000 });
    await page.getByRole("button", { name: "Draw area", exact: true }).click();
    const box = await page.getByLabel("Interactive Leaflet map").boundingBox();
    if (!box) throw new Error("No map");
    for (const [x, y] of [[-60,360],[40,360],[40,430],[-60,430]]) await page.mouse.click(box.x+box.width/2+x,box.y+y);
    const aoiPost = page.waitForResponse((response) => response.url().endsWith(`/projects/${project.id}/aois`) && response.request().method() === "POST", { timeout: 15000 });
    const saved = page.waitForResponse((response) => response.url().endsWith(`/investigations/${investigation.id}`) && response.request().method() === "PATCH", { timeout: 15000 });
    await page.getByRole("button", { name: "Finish area" }).click();
    const posted = await aoiPost;
    expect(posted.status()).toBe(201);
    const body = posted.request().postDataJSON();
    expect(body).toMatchObject({ name: "Leaflet live verification area", geometry: { type: "Polygon" } });
    expect(body.geometry.coordinates[0][0]).toEqual(body.geometry.coordinates[0].at(-1));
    expect(body.geometry.coordinates[0][0][0]).toBeGreaterThan(72);
    expect(body.geometry.coordinates[0][0][1]).toBeLessThan(20);
    expect((await saved).ok()).toBeTruthy();
    await expect(page.getByRole("button", { name: "Pan", exact: true })).toHaveAttribute("aria-pressed", "true");
    const updated = await (await api.get(`/local-api/api/v1/investigations/${investigation.id}`)).json();
    expect(updated.aoi_id).not.toBe(aoi.id);
    await page.reload();
    await page.getByRole("button", { name: "Fit area" }).click();
    await expect(page.locator(".leaflet-aoi-pane path")).toBeVisible();
    await expect(page.getByText(/Leaflet live verification area ·/)).toBeVisible();
    const nextTile = page.waitForResponse((response) => response.url().includes("/tiles/") && response.status() === 200, { timeout: 60000 });
    await page.locator("#map-date").click();
    await page.getByRole("option", { name: "Before imagery" }).click();
    await nextTile;
    await expect(page.getByText("Loading satellite imagery…", { exact: true })).not.toBeVisible({ timeout: 60000 });
    await expect(page.getByRole("button", { name: "Retry imagery" })).not.toBeVisible();
    await expect(page.locator(".leaflet-scene-imagery-pane img.leaflet-tile-loaded").first()).toBeVisible();
    await page.screenshot({ path: "test-results/leaflet-live.png", fullPage: true });
    const removed = page.waitForResponse((response) => response.url().endsWith(`/investigations/${investigation.id}`) && response.request().method() === "PATCH", { timeout: 15000 });
    await page.getByRole("button", { name: "Remove area" }).click();
    expect((await removed).request().postDataJSON()).toEqual({ aoi_id: null });
    await expect(page.locator(".leaflet-aoi-pane path")).toHaveCount(0);
    await page.reload();
    await expect(page.locator(".leaflet-aoi-pane path")).toHaveCount(0);
    const detached = await (await api.get(`/local-api/api/v1/investigations/${investigation.id}`)).json();
    expect(detached.aoi_id).toBeNull();
    expect(errors).toEqual([]);
  } finally {
    database(`import json,sys
from sqlalchemy import delete
from app.core.database import get_sync_session_factory
from app.models import User
p=json.load(sys.stdin)
with get_sync_session_factory()() as db:
 db.execute(delete(User).where(User.email==p['email']))
 db.commit()`);
  }
});
