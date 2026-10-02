/** Shared geospatial bounds and coordinate formatting. */

export interface Extent {
  lonMin: number;
  lonMax: number;
  latMin: number;
  latMax: number;
}

/** Default extent: Mumbai metropolitan region. */
export const DEFAULT_EXTENT: Extent = { lonMin: 72.55, lonMax: 73.25, latMin: 18.8, latMax: 19.35 };

export function formatLat(lat: number, digits = 4) {
  return `${Math.abs(lat).toFixed(digits)}°${lat >= 0 ? "N" : "S"}`;
}
export function formatLon(lon: number, digits = 4) {
  return `${Math.abs(lon).toFixed(digits)}°${lon >= 0 ? "E" : "W"}`;
}

/** Normalised (0–1, origin top-left) position → lon/lat within an extent. */
export function pointToLonLat(x: number, y: number, e: Extent) {
  return { lon: e.lonMin + x * (e.lonMax - e.lonMin), lat: e.latMax - y * (e.latMax - e.latMin) };
}
