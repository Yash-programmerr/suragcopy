import type { Config } from "tailwindcss";
import plugin from "tailwindcss/plugin";

import { fontSize, fonts, flattenColors, hexToChannels, layout, radii, shadows } from "./src/design/tokens";

/**
 * Colors are emitted as CSS variables holding space-separated RGB channels
 * so Tailwind's opacity modifier works (`bg-accent/15`) and future themes
 * (e.g. a light theme) only need to redefine variables.
 */
const flat = flattenColors();
const themeColors = Object.fromEntries(
  Object.keys(flat).map((name) => [name, `rgb(var(--c-${name}) / <alpha-value>)`])
);

const config: Config = {
  content: ["./src/**/*.{ts,tsx}"],
  darkMode: "class",
  theme: {
    colors: {
      transparent: "transparent",
      current: "currentColor",
      ...themeColors,
    },
    fontFamily: { sans: fonts.sans.split(", "), mono: fonts.mono.split(", ") },
    fontSize: fontSize as never,
    borderRadius: {
      none: "0",
      chip: radii.chip,
      control: radii.control,
      panel: radii.panel,
      full: "9999px",
    },
    boxShadow: { none: "none", float: shadows.float, pop: shadows.pop },
    extend: {
      spacing: {
        rail: `${layout.railCollapsed}px`,
        "rail-open": `${layout.railExpanded}px`,
        topbar: `${layout.topBar}px`,
        tabbar: `${layout.mobileTabBar}px`,
      },
      transitionTimingFunction: { out: "cubic-bezier(0.22, 1, 0.36, 1)" },
      keyframes: {
        shimmer: { "100%": { transform: "translateX(100%)" } },
        spin: { to: { transform: "rotate(360deg)" } },
        ping: { "75%, 100%": { transform: "scale(2.2)", opacity: "0" } },
        "fade-in": { from: { opacity: "0" }, to: { opacity: "1" } },
        "fade-out": { from: { opacity: "1" }, to: { opacity: "0" } },
        "pop-in": { from: { opacity: "0", transform: "translateY(4px) scale(0.98)" }, to: { opacity: "1", transform: "none" } },
        "pop-out": { from: { opacity: "1", transform: "none" }, to: { opacity: "0", transform: "scale(0.98)" } },
        "toast-in": { from: { opacity: "0", transform: "translateY(8px)" }, to: { opacity: "1", transform: "none" } },
        "toast-out": { from: { opacity: "1" }, to: { opacity: "0", transform: "translateY(4px)" } },
      },
      animation: {
        shimmer: "shimmer 1.6s ease-in-out infinite",
        ping: "ping 2s cubic-bezier(0, 0, 0.2, 1) infinite",
        "fade-in": "fade-in 160ms cubic-bezier(0.22,1,0.36,1)",
        "fade-out": "fade-out 120ms cubic-bezier(0.4,0,1,1) forwards",
        "pop-in": "pop-in 180ms cubic-bezier(0.22,1,0.36,1)",
        "pop-out": "pop-out 120ms cubic-bezier(0.4,0,1,1) forwards",
        "toast-in": "toast-in 220ms cubic-bezier(0.22,1,0.36,1)",
        "toast-out": "toast-out 140ms cubic-bezier(0.4,0,1,1) forwards",
      },
    },
  },
  plugins: [
    plugin(({ addBase }) => {
      const vars = Object.fromEntries(
        Object.entries(flat).map(([name, hex]) => [`--c-${name}`, hexToChannels(hex)])
      );
      addBase({ ":root": vars });
    }),
  ],
};

export default config;
