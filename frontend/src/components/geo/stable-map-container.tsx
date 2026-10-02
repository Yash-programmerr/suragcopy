"use client";

import * as React from "react";
import * as Leaflet from "leaflet";
import { createLeafletContext, LeafletProvider } from "@react-leaflet/core";
import { INDIA_CENTER, INDIA_ZOOM, MAP_MAX_ZOOM, MAP_MIN_ZOOM } from "./map-config";

/** React Leaflet v4's MapContainer can initialise one DOM node twice in Strict Mode.
 * This container keeps its context API and waits through the development effect replay. */
export function StableMapContainer({ children, className }: { children: React.ReactNode; className: string }) {
  const nodeRef = React.useRef<HTMLDivElement>(null);
  const mapRef = React.useRef<Leaflet.Map | null>(null);
  const removalRef = React.useRef<number | null>(null);
  const [context, setContext] = React.useState<ReturnType<typeof createLeafletContext> | null>(null);

  React.useEffect(() => {
    if (removalRef.current !== null) {
      window.clearTimeout(removalRef.current);
      removalRef.current = null;
    }
    if (nodeRef.current && !mapRef.current) {
      const map = Leaflet.map(nodeRef.current, {
        center: INDIA_CENTER, zoom: INDIA_ZOOM, minZoom: MAP_MIN_ZOOM, maxZoom: MAP_MAX_ZOOM,
        zoomControl: false,
      });
      mapRef.current = map;
      setContext(createLeafletContext(map));
    }
    return () => {
      removalRef.current = window.setTimeout(() => {
        mapRef.current?.remove();
        mapRef.current = null;
      }, 0);
    };
  }, []);

  return <div ref={nodeRef} className={className} aria-label="Interactive Leaflet map">
    {context && <LeafletProvider value={context}>{children}</LeafletProvider>}
  </div>;
}
