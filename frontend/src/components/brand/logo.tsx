import { cn } from "@/lib/cn";

/**
 * SURAG mark: a scene footprint (the skewed frame a satellite captures)
 * crossing the limb of the Earth. "Surag" (सुराग) means a clue or trace —
 * the footprint is where the trace is found.
 */
export function LogoMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 28 28" fill="none" aria-hidden className={cn("size-7", className)}>
      <circle cx="14" cy="14" r="11" stroke="currentColor" strokeWidth="1.5" className="text-ink" />
      <path d="M8.5 8.5 L23 11.5 L19.5 22 L5 19 Z" className="fill-accent/25 stroke-accent" strokeWidth="1.5" strokeLinejoin="round" />
      <circle cx="14" cy="15" r="1.4" className="fill-accent" />
    </svg>
  );
}

export function Wordmark({ className }: { className?: string }) {
  return <span className={cn("text-[13px] font-semibold tracking-[0.2em] text-ink", className)}>SURAG</span>;
}

export function Logo({ showWordmark = true, className }: { showWordmark?: boolean; className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-2.5", className)}>
      <LogoMark />
      {showWordmark && <Wordmark />}
      {!showWordmark && <span className="sr-only">SURAG</span>}
    </span>
  );
}
