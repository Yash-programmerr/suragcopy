"use client";

import { useEffect, useState } from "react";

/** Current UTC time as HH:MM:SS. `null` until mounted (avoids hydration mismatch). */
export function useUtcClock(): string | null {
  const [now, setNow] = useState<string | null>(null);
  useEffect(() => {
    const tick = () => setNow(new Date().toISOString().slice(11, 19));
    tick();
    const id = window.setInterval(tick, 1000);
    return () => window.clearInterval(id);
  }, []);
  return now;
}
