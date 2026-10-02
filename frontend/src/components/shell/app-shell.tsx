"use client";

import * as React from "react";
import { Suspense } from "react";

import { CommandPalette } from "./command-palette";
import { MobileTabBar } from "./mobile-tab-bar";
import { Rail } from "./rail";
import { TopBar } from "./top-bar";

const RAIL_KEY = "surag.rail.expanded";

/**
 * Application shell.
 *
 *   ┌────┬──────────────────────────────────────┐
 *   │    │ top bar: context · ⌘K · UTC · status │
 *   │ R  ├──────────────────────────────────────┤
 *   │ a  │                                      │
 *   │ i  │   workspace  (page or full-bleed map)│
 *   │ l  │                                      │
 *   └────┴──────────────────────────────────────┘
 *   phone: rail becomes a bottom tab bar
 *
 * Why a rail + thin header instead of a wide sidebar: the workspace is the
 * product. A geospatial analyst wants the maximum uninterrupted canvas, so
 * navigation shrinks to 64px and everything contextual lives in the header
 * or floats over the map.
 */
export function AppShell({ children }: { children: React.ReactNode }) {
  const [expanded, setExpanded] = React.useState(false);
  const [paletteOpen, setPaletteOpen] = React.useState(false);

  React.useEffect(() => {
    try {
      setExpanded(localStorage.getItem(RAIL_KEY) === "1");
    } catch {
      /* storage unavailable — stay collapsed */
    }
  }, []);

  const toggleRail = React.useCallback(() => {
    setExpanded((v) => {
      try {
        localStorage.setItem(RAIL_KEY, v ? "0" : "1");
      } catch {
        /* ignore */
      }
      return !v;
    });
  }, []);

  React.useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((o) => !o);
        return;
      }
      const t = e.target as HTMLElement | null;
      const typing = t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.isContentEditable);
      if (e.key === "[" && !typing && !e.metaKey && !e.ctrlKey) toggleRail();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [toggleRail]);

  return (
    <div className="flex h-dvh overflow-hidden bg-canvas">
      <a
        href="#main"
        className="sr-only z-[100] rounded-control bg-accent px-3 py-2 text-label text-on-accent focus:not-sr-only focus:absolute focus:left-3 focus:top-3"
      >
        Skip to content
      </a>

      {/* Reserved 64px column; the rail itself may expand over the workspace. */}
      <div className="relative z-40 hidden w-rail shrink-0 md:block">
        <Rail expanded={expanded} onToggle={toggleRail} />
      </div>

      <div className="flex min-w-0 flex-1 flex-col">
        {/* TopBar reads ?inv=/&from= for investigation-aware breadcrumbs, so
            (like Analyze itself) it needs a Suspense boundary around useSearchParams. */}
        <Suspense fallback={null}>
          <TopBar onOpenPalette={() => setPaletteOpen(true)} />
        </Suspense>
        <main id="main" tabIndex={-1} className="relative min-h-0 flex-1 overflow-y-auto outline-none">
          {children}
        </main>
        <MobileTabBar />
      </div>

      <CommandPalette open={paletteOpen} onOpenChange={setPaletteOpen} />
    </div>
  );
}
