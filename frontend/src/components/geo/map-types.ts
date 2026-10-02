import type * as React from "react";
import type { GeoJSONGeometry } from "@/lib/api/domain";

export type MapTool = "pan" | "draw" | "measure" | "layers";
export type MapSite = { id: string; geometry: GeoJSONGeometry; label: string };
export type MapScale = { label: string; width: number };
export type MapVisibility = { aoi: boolean; candidates: boolean; similar: boolean; footprint: boolean };

export type MapSurfaceProps = {
  tool?: MapTool;
  onToolChange?: (tool: MapTool) => void;
  onCoordinate?: (coordinate: { lat: number; lon: number } | null) => void;
  onScale?: (scale: MapScale) => void;
  aoi?: GeoJSONGeometry | null;
  sceneId?: string | null;
  sceneFootprint?: GeoJSONGeometry | null;
  candidates?: MapSite[];
  similarSites?: MapSite[];
  selectedCandidateId?: string | null;
  selectedSimilarId?: string | null;
  onCandidateSelect?: (id: string) => void;
  onSimilarSelect?: (id: string) => void;
  onDrawComplete?: (geometry: GeoJSONGeometry) => Promise<void> | void;
  onRemoveAoi?: () => Promise<void> | void;
  children?: React.ReactNode;
};
