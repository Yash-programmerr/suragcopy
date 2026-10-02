import {
  Bookmark,
  Crosshair,
  FolderSearch,
  FolderKanban,
  Globe,
  ListChecks,
  Settings,
  type LucideIcon,
} from "lucide-react";

/**
 * Single source of truth for application navigation. The rail, mobile tab
 * bar, breadcrumbs and command palette are all derived from this list, so
 * adding a route means adding one entry here.
 */
export interface NavEntry {
  href: string;
  label: string;
  /** One-line purpose, shown in the command palette. */
  description: string;
  icon: LucideIcon;
  /** Where the entry lives: main rail group or the pinned bottom group. */
  group: "primary" | "secondary";
}

export const NAV: NavEntry[] = [
  { href: "/", label: "Overview", description: "Start an investigation or resume one", icon: Globe, group: "primary" },
  { href: "/projects", label: "Projects", description: "Manage projects and create investigations", icon: FolderKanban, group: "primary" },
  { href: "/analyze", label: "Analyze", description: "Search imagery and inspect an area", icon: Crosshair, group: "primary" },
  { href: "/investigations", label: "Investigations", description: "Ongoing lines of inquiry", icon: FolderSearch, group: "primary" },
  { href: "/results", label: "Results", description: "Reviewable findings and evidence", icon: ListChecks, group: "primary" },
  { href: "/saved", label: "Saved", description: "Bookmarked locations and comparisons", icon: Bookmark, group: "primary" },
  { href: "/settings", label: "Settings", description: "Preferences and connection status", icon: Settings, group: "secondary" },
];

/** Pages reachable but not part of the main navigation. */
export const HIDDEN_ROUTES: Record<string, string> = {
  "/system": "Design system",
};

export function isActive(pathname: string, href: string) {
  return href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(href + "/");
}

export function labelFor(pathname: string): string {
  const match = NAV.find((n) => isActive(pathname, n.href));
  return match?.label ?? HIDDEN_ROUTES[pathname] ?? "SURAG";
}
