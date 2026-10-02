import { formatLat, formatLon } from "@/lib/geo";
import { cn } from "@/lib/cn";

/** Live cursor position. Mono + tabular so digits never jitter. */
export function CoordinateReadout({
  lat,
  lon,
  datum = "WGS 84",
  className,
}: {
  lat?: number;
  lon?: number;
  datum?: string;
  className?: string;
}) {
  const has = lat !== undefined && lon !== undefined;
  return (
    <div className={cn("surface-float flex items-center gap-3 rounded-control px-2.5 py-1.5", className)} aria-label="Cursor coordinates">
      <span className="coord min-w-[8.5ch]">{has ? formatLat(lat) : "——.————°"}</span>
      <span className="coord min-w-[9.5ch]">{has ? formatLon(lon) : "——.————°"}</span>
      <span className="text-micro text-ink3">{datum}</span>
    </div>
  );
}
