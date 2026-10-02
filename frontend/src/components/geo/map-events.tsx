"use client";

import * as React from "react";
import type * as Leaflet from "leaflet";
import { useMap } from "react-leaflet";
import type { MapScale, MapTool } from "./map-types";

type Props = {
  tool: MapTool;
  saving: boolean;
  onMapReady: (map: Leaflet.Map | null) => void;
  onPoint: (point: Leaflet.LatLng) => void;
  onCoordinate?: (coordinate: { lat: number; lon: number } | null) => void;
  onScale?: (scale: MapScale) => void;
};

function currentScale(map: Leaflet.Map): MapScale | null {
  const y = map.getSize().y / 2;
  const meters = map.distance(map.containerPointToLatLng([0, y]), map.containerPointToLatLng([100, y]));
  if (!Number.isFinite(meters) || meters <= 0) return null;
  const magnitude = 10 ** Math.floor(Math.log10(meters));
  const step = [1, 2, 3, 5, 10].filter((value) => value * magnitude <= meters).pop() ?? 1;
  const distance = step * magnitude;
  return { label: distance >= 1000 ? `${distance / 1000} km` : `${distance} m`, width: 100 * distance / meters };
}

/** Translate Leaflet events into the dashboard's existing callbacks. */
export function MapEvents({ tool, saving, onMapReady, onPoint, onCoordinate, onScale }: Props) {
  const map = useMap();
  const latest = React.useRef({ tool, saving, onPoint, onCoordinate, onScale, onMapReady });
  latest.current = { tool, saving, onPoint, onCoordinate, onScale, onMapReady };

  React.useEffect(() => {
    const resize = new ResizeObserver(() => map.invalidateSize({ pan: false }));
    resize.observe(map.getContainer());
    const updateScale = () => {
      const scale = currentScale(map);
      if (scale) latest.current.onScale?.(scale);
    };
    const move = (event: Leaflet.LeafletMouseEvent) => latest.current.onCoordinate?.({ lat: event.latlng.lat, lon: event.latlng.lng });
    const out = () => latest.current.onCoordinate?.(null);
    const click = (event: Leaflet.LeafletMouseEvent) => {
      if (!latest.current.saving && (latest.current.tool === "draw" || latest.current.tool === "measure")) latest.current.onPoint(event.latlng);
    };
    map.on("moveend zoomend resize", updateScale);
    map.on("mousemove", move);
    map.on("mouseout", out);
    map.on("click", click);
    map.invalidateSize({ pan: false });
    updateScale();
    latest.current.onMapReady(map);
    return () => {
      resize.disconnect();
      map.off("moveend zoomend resize", updateScale);
      map.off("mousemove", move);
      map.off("mouseout", out);
      map.off("click", click);
      latest.current.onMapReady(null);
    };
  }, [map]);

  React.useEffect(() => {
    if (tool === "draw" || tool === "measure") map.doubleClickZoom.disable();
    else map.doubleClickZoom.enable();
  }, [map, tool]);
  return null;
}
