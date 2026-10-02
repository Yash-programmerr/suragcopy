import { colors } from "@/design/tokens";
import { cn } from "@/lib/cn";

/**
 * Confidence / similarity indicator.
 * Visual rules for all scores in SURAG:
 *   • 0–1 scale, shown as a thin track with quarter ticks
 *   • fill color steps through the sequential data ramp (never red/green —
 *     a score is a magnitude, not a verdict)
 *   • the number is always shown, tabular, to two decimals
 */
export function ConfidenceMeter({ value, label, className }: { value: number; label: string; className?: string }) {
  const v = Math.min(1, Math.max(0, value));
  const ramp = colors.data.ramp;
  const color = ramp[Math.min(ramp.length - 1, Math.floor(v * ramp.length))];
  return (
    <div className={cn("flex items-center gap-3", className)}>
      <span className="w-24 shrink-0 truncate text-meta text-ink2">{label}</span>
      <div role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={1} aria-valuenow={v} className="relative h-1.5 flex-1 rounded-full bg-well">
        <div className="h-full rounded-full transition-[width] duration-300 ease-out" style={{ width: `${v * 100}%`, background: color }} />
        {[0.25, 0.5, 0.75].map((t) => (
          <span key={t} aria-hidden className="absolute top-1/2 h-2.5 w-px -translate-y-1/2 bg-canvas/80" style={{ left: `${t * 100}%` }} />
        ))}
      </div>
      <span className="num w-9 shrink-0 text-right text-meta text-ink">{v.toFixed(2)}</span>
    </div>
  );
}
