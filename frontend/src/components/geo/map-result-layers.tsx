"use client";

import * as React from "react";
import type { Geometry } from "geojson";
import type * as Leaflet from "leaflet";
import { CircleMarker, GeoJSON, Pane, Polygon, Polyline } from "react-leaflet";
import type { GeoJSONGeometry } from "@/lib/api/domain";
import type { MapSite, MapTool, MapVisibility } from "./map-types";

type Props = {
  aoi: GeoJSONGeometry | null;
  footprint: GeoJSONGeometry | null;
  candidates: MapSite[];
  similar: MapSite[];
  selectedCandidateId: string | null;
  selectedSimilarId: string | null;
  points: Leaflet.LatLng[];
  tool: MapTool;
  visible: MapVisibility;
  onCandidateSelect?: (id: string) => void;
  onSimilarSelect?: (id: string) => void;
};

function SiteLayer({ site, selected, color, onSelect }: { site: MapSite; selected: boolean; color: string; onSelect?: (id: string) => void }) {
  const onEachFeature = React.useCallback((_feature: GeoJSON.Feature, layer: Leaflet.Layer) => {
    const label = document.createElement("span");
    label.textContent = site.label;
    layer.bindTooltip(label, { sticky: true });
  }, [site.label]);
  return <GeoJSON
    key={`${site.id}:${selected}`}
    data={site.geometry as Geometry}
    style={{ color: selected ? "#ffffff" : color, weight: selected ? 3 : 2, fillOpacity: selected ? 0.4 : 0.22, bubblingMouseEvents: false }}
    onEachFeature={onEachFeature}
    eventHandlers={{ click: () => onSelect?.(site.id) }}
  />;
}

/** All real backend geometries stay in their existing GeoJSON coordinate order. */
export function MapResultLayers({ aoi, footprint, candidates, similar, selectedCandidateId, selectedSimilarId, points, tool, visible, onCandidateSelect, onSimilarSelect }: Props) {
  return <>
    <Pane name="scene-footprint" style={{ zIndex: 410 }}>
      {visible.footprint && footprint && <GeoJSON key={JSON.stringify(footprint)} data={footprint as Geometry} interactive={false} style={{ color: "#9fcbd0", weight: 1.5, dashArray: "6 5", fill: false }} />}
    </Pane>
    <Pane name="aoi" style={{ zIndex: 420 }}>
      {visible.aoi && aoi && <GeoJSON key={JSON.stringify(aoi)} data={aoi as Geometry} interactive={false} style={{ color: "#68d0ee", weight: 2, fillOpacity: 0.12 }} />}
    </Pane>
    <Pane name="similar-sites" style={{ zIndex: 430 }}>
      {visible.similar && similar.map((site) => <SiteLayer key={site.id} site={site} selected={site.id === selectedSimilarId} color="#c991f0" onSelect={tool === "pan" || tool === "layers" ? onSimilarSelect : undefined} />)}
    </Pane>
    <Pane name="change-candidates" style={{ zIndex: 440 }}>
      {visible.candidates && candidates.map((site) => <SiteLayer key={site.id} site={site} selected={site.id === selectedCandidateId} color="#f4bc64" onSelect={tool === "pan" || tool === "layers" ? onCandidateSelect : undefined} />)}
    </Pane>
    <Pane name="drawing" style={{ zIndex: 450 }}>
      {tool === "draw" && points.length >= 3 && <Polygon positions={points} interactive={false} pathOptions={{ color: "#f4bc64", weight: 2, dashArray: "5 5", fillOpacity: 0.12 }} />}
      {points.length >= 2 && (tool !== "draw" || points.length < 3) && <Polyline positions={points} interactive={false} pathOptions={{ color: "#f4bc64", weight: 2, dashArray: "5 5" }} />}
      {points.map((point, index) => <CircleMarker key={index} center={point} radius={4} interactive={false} pathOptions={{ color: "#f4bc64", fillColor: "#f4bc64", fillOpacity: 1 }} />)}
    </Pane>
  </>;
}
