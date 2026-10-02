"use client";

import * as React from "react";
import { motion } from "framer-motion";

import { panelFrom } from "@/design/motion";
import { cn } from "@/lib/cn";

/**
 * Workspace — the slot layout every map-centred screen uses.
 *
 * Desktop (lg+): `canvas` fills the whole workspace; the other slots float
 * above it on a 3-column overlay grid:
 *
 *      ┌ left ─────┐   ┌ toolbar ┐   ┌────── right ┐
 *      │           │                 │             │
 *      └───────────┘                 └─────────────┘
 *      ┌ hud ──────────────────────── legend ─────┐
 *      └ dock (timeline / filmstrip) ─────────────┘
 *
 * Below lg: the canvas becomes a fixed-height block and all slots stack
 * beneath it in reading order, inside a scrolling column.
 * Slots are optional. The canvas is a sibling, never a parent, of the
 * overlays so a real map can replace <MapSurface> without touching layout.
 */
export function Workspace({
  canvas,
  left,
  right,
  toolbar,
  hud,
  legend,
  dock,
  className,
}: {
  canvas: React.ReactNode;
  left?: React.ReactNode;
  right?: React.ReactNode;
  toolbar?: React.ReactNode;
  hud?: React.ReactNode;
  legend?: React.ReactNode;
  dock?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("relative flex min-h-full flex-col lg:absolute lg:inset-0 lg:block lg:min-h-0", className)}>
      <div className="relative h-[42dvh] min-h-64 shrink-0 lg:absolute lg:inset-0 lg:h-auto">{canvas}</div>

      <div
        className={cn(
          "pointer-events-none relative flex flex-1 flex-col gap-3 p-3",
          "lg:absolute lg:inset-0 lg:grid lg:grid-cols-[minmax(280px,340px)_1fr_minmax(280px,360px)] lg:grid-rows-[minmax(0,1fr)_auto] lg:gap-3 lg:p-4"
        )}
      >
        {toolbar && <div className="pointer-events-auto order-first flex justify-center lg:order-none lg:col-start-2 lg:row-start-1 lg:self-start">{toolbar}</div>}
        {left && <SlotWrap edge="left" className="lg:col-start-1 lg:row-start-1">{left}</SlotWrap>}
        {right && <SlotWrap edge="right" className="lg:col-start-3 lg:row-start-1">{right}</SlotWrap>}
        {(hud || legend || dock) && (
          <div className="pointer-events-none flex flex-col gap-3 lg:col-span-3 lg:row-start-2">
            {(hud || legend) && (
              <div className="pointer-events-none hidden items-end justify-between gap-4 lg:flex">
                <div className="pointer-events-auto">{hud}</div>
                <div className="pointer-events-auto">{legend}</div>
              </div>
            )}
            {dock && <SlotWrap edge="bottom">{dock}</SlotWrap>}
          </div>
        )}
      </div>
    </div>
  );
}

function SlotWrap({ edge, className, children }: { edge: "left" | "right" | "bottom"; className?: string; children: React.ReactNode }) {
  return (
    <motion.div
      variants={panelFrom(edge)}
      initial="hidden"
      animate="visible"
      className={cn("pointer-events-auto flex min-h-0 flex-col [&>*]:min-h-0", edge !== "bottom" && "lg:max-h-full", className)}
    >
      {children}
    </motion.div>
  );
}
