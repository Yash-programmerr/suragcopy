import { clsx, type ClassValue } from "clsx";
import { extendTailwindMerge } from "tailwind-merge";

import { fontSize, radii, shadows } from "@/design/tokens";

/**
 * tailwind-merge must know our custom scale, otherwise `text-body` would be
 * mistaken for a color and silently dropped when merged with `text-ink`.
 */
const twMerge = extendTailwindMerge({
  extend: {
    classGroups: {
      "font-size": [{ text: Object.keys(fontSize) }],
      rounded: [{ rounded: Object.keys(radii) }],
      shadow: [{ shadow: Object.keys(shadows) }],
    },
  },
});

/** Merge conditional class names, resolving Tailwind conflicts. */
export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}
