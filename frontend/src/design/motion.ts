/**
 * SURAG motion system.
 *
 * Principles
 *  1. Motion answers an action or reveals a change — it never idles.
 *  2. Things move like physical objects: quick departure, soft arrival
 *     (ease-out curves, no bounce, no overshoot).
 *  3. Distances are short (≤ 8px for UI, ≤ 16px for panels). Work is never
 *     blocked by an animation; nothing exceeds 400ms except the one-time
 *     Overview hero draw-in.
 *  4. prefers-reduced-motion is honoured globally via <MotionConfig
 *     reducedMotion="user"> plus a CSS fallback in globals.css.
 */
import type { Transition, Variants } from "framer-motion";

export const ease = {
  /** Default: fast start, long soft landing. */
  out: [0.22, 1, 0.36, 1] as const,
  /** For elements leaving. */
  in: [0.4, 0, 1, 1] as const,
  /** For elements that move but stay on screen. */
  inOut: [0.65, 0, 0.35, 1] as const,
};

export const duration = {
  instant: 0.08,
  fast: 0.14,
  base: 0.22,
  slow: 0.36,
  /** Reserved for the single hero draw-in. */
  reveal: 1.4,
} as const;

export const transition = {
  fast: { duration: duration.fast, ease: ease.out } satisfies Transition,
  base: { duration: duration.base, ease: ease.out } satisfies Transition,
  slow: { duration: duration.slow, ease: ease.out } satisfies Transition,
  /** Panels that slide in from an edge. */
  panel: { type: "spring", stiffness: 420, damping: 42, mass: 0.9 } satisfies Transition,
} as const;

/** Route-level enter. One subtle fade + 6px rise; no exit choreography. */
export const pageEnter: Variants = {
  hidden: { opacity: 0, y: 6 },
  visible: { opacity: 1, y: 0, transition: transition.base },
};

/** Overlays (dialog, palette): scale from 0.98, fade. */
export const overlay: Variants = {
  hidden: { opacity: 0, scale: 0.98, y: 4 },
  visible: { opacity: 1, scale: 1, y: 0, transition: transition.base },
  exit: { opacity: 0, scale: 0.99, transition: { duration: duration.fast, ease: ease.in } },
};

/** Floating map panels: slide from their anchored edge. */
export const panelFrom = (edge: "left" | "right" | "bottom"): Variants => {
  const axis = edge === "bottom" ? { y: 16 } : { x: edge === "left" ? -16 : 16 };
  return {
    hidden: { opacity: 0, ...axis },
    visible: { opacity: 1, x: 0, y: 0, transition: transition.panel },
    exit: { opacity: 0, ...axis, transition: { duration: duration.fast, ease: ease.in } },
  };
};

/** For small groups only (≤ 6 items). Do not stagger long lists. */
export const stagger = (step = 0.04): Variants => ({
  hidden: {},
  visible: { transition: { staggerChildren: step } },
});
