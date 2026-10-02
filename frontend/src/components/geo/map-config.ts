/** Satellite source can be replaced with an authorised local XYZ endpoint later. */
export const SATELLITE_TILE_URL = process.env.NEXT_PUBLIC_SATELLITE_TILE_URL
  ?? "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}";

export const SATELLITE_ATTRIBUTION = process.env.NEXT_PUBLIC_SATELLITE_ATTRIBUTION
  ?? 'Source: Esri, Vantor, Earthstar Geographics, and the GIS User Community';

export const INDIA_CENTER: [number, number] = [22.5937, 78.9629];
export const INDIA_ZOOM = 5;
export const MAP_MIN_ZOOM = 3;
export const MAP_MAX_ZOOM = 19;

/** Mirrors the current backend AOI pilot boundary (backend/app/core/geo.py). */
export const AOI_PILOT_BOUNDS = { west: 72.55, south: 18.8, east: 73.25, north: 19.35 };
