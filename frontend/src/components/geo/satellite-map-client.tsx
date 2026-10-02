"use client";

import * as React from "react";
import * as Leaflet from "leaflet";
import { Pane, TileLayer } from "react-leaflet";
import { Button } from "@/components/ui/button";
import { imageryApi, type GeoJSONGeometry } from "@/lib/api/domain";
import { AOI_PILOT_BOUNDS, INDIA_CENTER, INDIA_ZOOM, MAP_MAX_ZOOM, SATELLITE_ATTRIBUTION, SATELLITE_TILE_URL } from "./map-config";
import { MapEvents } from "./map-events";
import { MapResultLayers } from "./map-result-layers";
import { StableMapContainer } from "./stable-map-container";
import type { MapSurfaceProps, MapSite, MapVisibility } from "./map-types";

const EMPTY_SITES: MapSite[] = [];

function geometryBounds(geometry: GeoJSONGeometry | null): Leaflet.LatLngBounds | null {
  if (!geometry) return null;
  const bounds = Leaflet.geoJSON(geometry as GeoJSON.Geometry).getBounds();
  return bounds.isValid() ? bounds : null;
}

function fitGeometry(map: Leaflet.Map, bounds: Leaflet.LatLngBounds, maxZoom = 15) {
  const desktop = map.getSize().x >= 1024;
  map.fitBounds(bounds, {
    paddingTopLeft: desktop ? [370, 100] : [24, 100],
    paddingBottomRight: desktop ? [390, 200] : [24, 36],
    maxZoom, animate: false,
  });
}

export function SatelliteMapClient({
  tool = "pan", onToolChange, onCoordinate, onScale, aoi = null,
  sceneId = null, sceneFootprint = null, candidates = EMPTY_SITES, similarSites = EMPTY_SITES,
  selectedCandidateId = null, selectedSimilarId = null,
  onCandidateSelect, onSimilarSelect, onDrawComplete, onRemoveAoi, children,
}: MapSurfaceProps) {
  const [map, setMap] = React.useState<Leaflet.Map | null>(null);
  const [points, setPoints] = React.useState<Leaflet.LatLng[]>([]);
  const [saving, setSaving] = React.useState(false);
  const [removingAoi, setRemovingAoi] = React.useState(false);
  const savingRef = React.useRef(false);
  const [drawError, setDrawError] = React.useState<string | null>(null);
  const [satelliteStatus, setSatelliteStatus] = React.useState<"loading" | "ready" | "error">("loading");
  const [imageryStatus, setImageryStatus] = React.useState<"idle" | "loading" | "ready" | "error">("idle");
  const [imageryVisible, setImageryVisible] = React.useState(true);
  const [opacity, setOpacity] = React.useState(1);
  const [visible, setVisible] = React.useState<MapVisibility>({ aoi: true, candidates: true, similar: true, footprint: true });
  const satelliteRef = React.useRef<Leaflet.TileLayer | null>(null);
  const imageryRef = React.useRef<Leaflet.TileLayer | null>(null);
  const satelliteFailed = React.useRef(false);
  const imageryFailed = React.useRef(false);
  const fittedAoi = React.useRef<string | null>(null);

  const onPoint = React.useCallback((point: Leaflet.LatLng) => {
    setDrawError(null);
    setPoints((previous) => previous.at(-1)?.equals(point) ? previous : [...previous, point]);
  }, []);

  React.useEffect(() => {
    setPoints([]);
    setDrawError(null);
  }, [tool]);

  React.useEffect(() => {
    if (!aoi) { fittedAoi.current = null; return; }
    if (!map) return;
    const signature = JSON.stringify(aoi);
    if (signature === fittedAoi.current) return;
    const bounds = geometryBounds(aoi);
    if (bounds) { fittedAoi.current = signature; fitGeometry(map, bounds); }
  }, [map, aoi]);

  const selectedCandidate = candidates.find((site) => site.id === selectedCandidateId);
  const selectedSimilar = similarSites.find((site) => site.id === selectedSimilarId);
  React.useEffect(() => {
    if (!map || !selectedCandidate) return;
    setVisible((previous) => previous.candidates ? previous : { ...previous, candidates: true });
    const bounds = geometryBounds(selectedCandidate.geometry);
    if (bounds) fitGeometry(map, bounds, 18);
  }, [map, selectedCandidate]);
  React.useEffect(() => {
    if (!map || !selectedSimilar) return;
    setVisible((previous) => previous.similar ? previous : { ...previous, similar: true });
    const bounds = geometryBounds(selectedSimilar.geometry);
    if (bounds) fitGeometry(map, bounds, 17);
  }, [map, selectedSimilar]);

  const finish = async () => {
    if (points.length < 3 || savingRef.current || !onDrawComplete) return;
    const coordinates = points.map((point) => [point.lng, point.lat]);
    if (coordinates.some(([lng, lat]) => !Number.isFinite(lng) || !Number.isFinite(lat) || lng < -180 || lng > 180 || lat < -90 || lat > 90)) {
      setDrawError("Area contains invalid coordinates."); return;
    }
    if (new Set(coordinates.map(([lng, lat]) => `${lng},${lat}`)).size < 3) {
      setDrawError("Choose at least three different vertices."); return;
    }
    const geometry = Leaflet.polygon(points).toGeoJSON().geometry;
    const ring = geometry.coordinates[0];
    if (geometry.type !== "Polygon" || !ring || ring.length < 4 || ring[0][0] !== ring.at(-1)?.[0] || ring[0][1] !== ring.at(-1)?.[1]) {
      setDrawError("Area boundary is incomplete."); return;
    }
    if (coordinates.some(([lng, lat]) => lng < AOI_PILOT_BOUNDS.west || lng > AOI_PILOT_BOUNDS.east || lat < AOI_PILOT_BOUNDS.south || lat > AOI_PILOT_BOUNDS.north)) {
      setDrawError("Area is outside the current Maharashtra pilot region. Zoom to the pilot region before drawing."); return;
    }
    const area = coordinates.reduce((sum, point, index) => {
      const next = coordinates[(index + 1) % coordinates.length];
      return sum + point[0] * next[1] - next[0] * point[1];
    }, 0);
    if (Math.abs(area) < 1e-12) { setDrawError("Choose at least three vertices that enclose an area."); return; }
    savingRef.current = true;
    setSaving(true);
    setDrawError(null);
    try {
      await onDrawComplete(geometry);
      setPoints([]);
    } catch (error) {
      setDrawError(error instanceof Error ? error.message : "Area could not be saved. Adjust the boundary and retry.");
    } finally { savingRef.current = false; setSaving(false); }
  };
  const distance = points.reduce((sum, point, index) => sum + (index ? point.distanceTo(points[index - 1]) : 0), 0);
  const fitArea = () => {
    if (!map) return;
    const bounds = geometryBounds(aoi);
    if (bounds) fitGeometry(map, bounds);
    else map.setView(INDIA_CENTER, INDIA_ZOOM, { animate: false });
  };
  const removeArea = async () => {
    if (!onRemoveAoi || removingAoi) return;
    setRemovingAoi(true);
    try { await onRemoveAoi(); }
    finally { setRemovingAoi(false); }
  };
  const setVisibility = (name: keyof MapVisibility, next: boolean) => setVisible((previous) => ({ ...previous, [name]: next }));
  const sceneBounds = React.useMemo(() => geometryBounds(sceneFootprint), [sceneFootprint]);

  return <div className="map-surface absolute inset-0 isolate overflow-hidden bg-[#dbe2e4]">
    <StableMapContainer className={`leaflet-container absolute inset-0 z-0 h-full w-full ${tool === "draw" || tool === "measure" ? "map-crosshair" : ""}`}>
      <MapEvents tool={tool} saving={saving} onMapReady={setMap} onPoint={onPoint} onCoordinate={onCoordinate} onScale={onScale} />
      <Pane name="satellite-base" style={{ zIndex: 200 }}>
        <TileLayer
          ref={satelliteRef} url={SATELLITE_TILE_URL} attribution={SATELLITE_ATTRIBUTION}
          maxNativeZoom={19} maxZoom={MAP_MAX_ZOOM} noWrap
          eventHandlers={{
            loading: () => { satelliteFailed.current = false; setSatelliteStatus("loading"); },
            tileerror: () => { satelliteFailed.current = true; setSatelliteStatus("error"); },
            load: () => setSatelliteStatus(satelliteFailed.current ? "error" : "ready"),
          }}
        />
      </Pane>
      <Pane name="scene-imagery" style={{ zIndex: 300 }}>
        {sceneId && imageryVisible && <TileLayer
          key={sceneId} ref={imageryRef} url={imageryApi.tileUrl(sceneId)} opacity={opacity}
          tileSize={256} maxNativeZoom={18} maxZoom={MAP_MAX_ZOOM} noWrap bounds={sceneBounds ?? undefined}
          eventHandlers={{
            loading: () => { imageryFailed.current = false; setImageryStatus("loading"); },
            tileerror: () => { imageryFailed.current = true; setImageryStatus("error"); },
            load: () => setImageryStatus(imageryFailed.current ? "error" : "ready"),
          }}
        />}
      </Pane>
      <MapResultLayers aoi={aoi} footprint={sceneFootprint} candidates={candidates} similar={similarSites}
        selectedCandidateId={selectedCandidateId} selectedSimilarId={selectedSimilarId} points={points} tool={tool}
        visible={visible} onCandidateSelect={onCandidateSelect} onSimilarSelect={onSimilarSelect} />
    </StableMapContainer>

    <div className="map-controls absolute left-1/2 top-3 z-10 flex w-max max-w-[calc(100%-24px)] -translate-x-1/2 flex-col items-center gap-2 lg:top-[68px]">
      <div className="surface-float flex items-center gap-1 rounded-control p-1">
        <Button size="sm" aria-label="Zoom in" disabled={!map} onClick={() => map?.zoomIn()}>+</Button>
        <Button size="sm" aria-label="Zoom out" disabled={!map} onClick={() => map?.zoomOut()}>−</Button>
        <Button size="sm" disabled={!map} onClick={fitArea}>Fit area</Button>
        {aoi && onRemoveAoi && <Button size="sm" onClick={() => void removeArea()} loading={removingAoi} disabled={removingAoi || saving}>Remove area</Button>}
        <Button size="sm" disabled={!map} onClick={() => map?.setView(INDIA_CENTER, INDIA_ZOOM, { animate: false })}>India</Button>
      </div>
      {satelliteStatus === "loading" && <p role="status" className="surface-float rounded-control p-2 text-meta">Loading satellite map…</p>}
      {satelliteStatus === "error" && <p role="alert" className="surface-float max-w-64 rounded-control p-2 text-meta">Satellite basemap could not load. Check your internet connection. <Button size="sm" onClick={() => satelliteRef.current?.redraw()}>Retry satellite map</Button></p>}
      {(tool === "draw" || tool === "measure") && <div className="surface-float w-64 space-y-2 rounded-control p-3 text-meta">
        <p>{tool === "draw" ? "Click vertices to define an area in the Maharashtra pilot (up to 100 km²)." : "Click points to measure distance."}</p>
        <p aria-live="polite">{points.length} points{tool === "measure" ? ` · ${distance >= 1000 ? `${(distance / 1000).toFixed(2)} km` : `${distance.toFixed(0)} m`}` : ""}</p>
        <div className="flex flex-wrap gap-1">
          {tool === "draw" && <Button size="sm" onClick={() => void finish()} loading={saving} disabled={points.length < 3 || !onDrawComplete}>Finish area</Button>}
          <Button size="sm" disabled={saving || !points.length} onClick={() => setPoints((previous) => previous.slice(0, -1))}>Undo</Button>
          <Button size="sm" disabled={saving || !points.length} onClick={() => { setPoints([]); setDrawError(null); }}>Clear</Button>
          <Button size="sm" disabled={saving} onClick={() => onToolChange?.("pan")}>Done</Button>
        </div>
        {drawError && <p role="alert">{drawError}</p>}
      </div>}
      {tool === "layers" && <section aria-label="Map layers" className="surface-float w-64 space-y-3 rounded-control p-3 text-meta">
        <p>Basemap: satellite imagery</p>
        <label className="flex items-center gap-2"><input type="checkbox" checked={imageryVisible} onChange={(event) => setImageryVisible(event.target.checked)} />Satellite imagery{!sceneId && " · no scene"}</label>
        <label className="block">Imagery opacity · {Math.round(opacity * 100)}%<input aria-label="Imagery opacity" className="w-full" type="range" min="0" max="1" step="0.05" value={opacity} onChange={(event) => setOpacity(Number(event.target.value))} /></label>
        {(Object.entries({ aoi: "Area of interest", footprint: "Scene footprint", candidates: "Change candidates", similar: "Similar sites" }) as [keyof MapVisibility, string][]).map(([key, label]) => <label key={key} className="flex items-center gap-2"><input type="checkbox" checked={visible[key]} onChange={(event) => setVisibility(key, event.target.checked)} />{label}</label>)}
        <Button size="sm" onClick={() => onToolChange?.("pan")}>Close layers</Button>
      </section>}
      {sceneId && imageryVisible && imageryStatus === "loading" && <p role="status" className="surface-float rounded-control p-2 text-meta">Loading satellite imagery…</p>}
      {sceneId && imageryVisible && imageryStatus === "error" && <p role="alert" className="surface-float max-w-64 rounded-control p-2 text-meta">Some scene tiles could not load. Check your session and backend connection. <Button size="sm" onClick={() => imageryRef.current?.redraw()}>Retry imagery</Button></p>}
    </div>
    {children}
  </div>;
}
