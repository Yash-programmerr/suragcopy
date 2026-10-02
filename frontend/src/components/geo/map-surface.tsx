"use client";

import dynamic from "next/dynamic";
import type { MapSurfaceProps } from "./map-types";

export type { MapTool, MapSite, MapScale } from "./map-types";

/** Keep Leaflet and React Leaflet out of Next.js server rendering. */
const SatelliteMapClient = dynamic(
  () => import("./satellite-map-client").then((module) => module.SatelliteMapClient),
  { ssr: false, loading: () => <div className="absolute inset-0 bg-[#dbe2e4]" role="status" aria-label="Loading satellite map" /> },
);

export function MapSurface(props: MapSurfaceProps) {
  return <SatelliteMapClient {...props} />;
}
