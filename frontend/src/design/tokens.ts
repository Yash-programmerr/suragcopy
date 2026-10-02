/**
 * SURAG design tokens — the single source of truth.
 *
 * Everything visual (Tailwind theme, CSS variables, future canvas / map /
 * chart code) derives from this file. Never hard-code a hex value in a
 * component; add or reuse a token here instead.
 *
 * Palette rationale: the base is a blue-green graphite (night-side ocean as
 * seen from orbit), not neutral black. The single brand accent is the pale
 * blue of Earth's atmospheric limb. Amber is reserved for "changed / after"
 * data, green for confirmed data. Status colors carry meaning only.
 */

export const colors = {
  /** Application canvas — the deepest layer. */
  canvas: "#0A1115",
  /** Default panel / card surface. */
  surface: "#0F181D",
  /** Elevated surface: menus, dialogs, hovered rows. */
  raised: "#16222A",
  /** Inset wells: inputs, code, tracks. */
  well: "#0C1519",

  /** Hairlines and dividers. */
  line: "#1F2D35",
  /** Control borders, emphasised dividers. */
  lineStrong: "#2E404B",

  /** Text, in descending emphasis. All pass WCAG AA on canvas/surface
   *  except ink-4, which is for disabled and decorative text only. */
  ink: "#E7EDEB",
  ink2: "#A7B5B9",
  ink3: "#7A8B92",
  ink4: "#4D5D65",

  /** Brand accent — atmospheric limb blue. */
  accent: "#79B5E2",
  accentHi: "#A3CFF0",
  /** Text/icon color placed ON a solid accent fill. */
  onAccent: "#07131B",

  /** Semantic status. */
  ok: "#5DBB94", // confirmed / verified data
  warn: "#E3AE55", // needs attention
  danger: "#E86F60", // failed / destructive
  info: "#79B5E2", // neutral information (shares hue with accent)

  /** Data & map palette. */
  data: {
    before: "#6BA4D3",
    after: "#E3A857",
    gain: "#4FAE86",
    loss: "#D9694F",
    /** Sequential ramp for density / confidence / similarity. Low → high. */
    ramp: ["#173840", "#21606A", "#31908D", "#7CC5B1", "#D4F0E1"],
  },

  /** Placeholder map surface (until real tiles arrive in a later phase). */
  map: {
    land: "#0E1A20",
    water: "#0A1317",
    graticule: "#1A2830",
    contour: "#24353E",
    contourIndex: "#365060",
    footprint: "#79B5E2",
  },
} as const;

export const fonts = {
  sans: '"Instrument Sans Variable", "Instrument Sans", ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif',
  mono: '"JetBrains Mono Variable", "JetBrains Mono", ui-monospace, "SF Mono", Menlo, Consolas, monospace',
} as const;

/**
 * Type scale. [size, { lineHeight, letterSpacing, fontWeight }]
 * Base UI size is 14px: dense enough for analysis, still comfortable.
 * Large sizes tighten tracking; small sizes stay neutral.
 */
export const fontSize = {
  display: ["clamp(2.5rem, 1.6rem + 3.6vw, 4.5rem)", { lineHeight: "1.02", letterSpacing: "-0.035em", fontWeight: "500" }],
  title: ["2rem", { lineHeight: "2.375rem", letterSpacing: "-0.025em", fontWeight: "500" }],
  heading: ["1.375rem", { lineHeight: "1.75rem", letterSpacing: "-0.015em", fontWeight: "550" }],
  subhead: ["1.0625rem", { lineHeight: "1.5rem", letterSpacing: "-0.005em", fontWeight: "550" }],
  "body-lg": ["1rem", { lineHeight: "1.625rem" }],
  body: ["0.875rem", { lineHeight: "1.375rem" }],
  label: ["0.8125rem", { lineHeight: "1rem", fontWeight: "550" }],
  meta: ["0.75rem", { lineHeight: "1rem", letterSpacing: "0.005em" }],
  micro: ["0.6875rem", { lineHeight: "0.875rem", letterSpacing: "0.01em" }],
} as const;

export const radii = {
  chip: "4px", // badges, keycaps, tiny elements
  control: "6px", // buttons, inputs, menu items
  panel: "10px", // panels, cards, dialogs
} as const;

export const shadows = {
  /** Panels floating above a map or page. */
  float: "0 1px 0 0 rgb(255 255 255 / 0.04) inset, 0 16px 40px -16px rgb(0 0 0 / 0.65), 0 2px 6px -2px rgb(0 0 0 / 0.4)",
  /** Menus, tooltips, popovers. */
  pop: "0 1px 0 0 rgb(255 255 255 / 0.04) inset, 0 10px 28px -10px rgb(0 0 0 / 0.7)",
} as const;

/** Layout constants shared by the shell and workspace components. */
export const layout = {
  railCollapsed: 64,
  railExpanded: 224,
  topBar: 52,
  mobileTabBar: 60,
} as const;

/* ------------------------------------------------------------------ */
/* Helpers used by tailwind.config.ts to emit CSS variables.           */
/* ------------------------------------------------------------------ */

export function hexToChannels(hex: string): string {
  const h = hex.replace("#", "");
  const n = parseInt(h, 16);
  return `${(n >> 16) & 255} ${(n >> 8) & 255} ${n & 255}`;
}

const kebab = (s: string) => s.replace(/[A-Z]/g, (m) => "-" + m.toLowerCase());

/** Flattens the palette into { "canvas": "#…", "data-before": "#…", … }. */
export function flattenColors(): Record<string, string> {
  const out: Record<string, string> = {};
  const walk = (obj: Record<string, unknown>, prefix: string) => {
    for (const [key, value] of Object.entries(obj)) {
      const name = prefix ? `${prefix}-${kebab(key)}` : kebab(key);
      if (typeof value === "string") out[name] = value;
      else if (Array.isArray(value)) value.forEach((v, i) => (out[`${name}-${i + 1}`] = v as string));
      else walk(value as Record<string, unknown>, name);
    }
  };
  walk(colors as unknown as Record<string, unknown>, "");
  return out;
}
