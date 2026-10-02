"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { CornerDownLeft, Palette, Search } from "lucide-react";
import type { LucideIcon } from "lucide-react";

import { Dialog, DialogContent } from "@/components/ui/dialog";
import { Kbd } from "@/components/ui/kbd";
import { cn } from "@/lib/cn";
import { NAV } from "@/lib/navigation";

interface Command {
  id: string;
  label: string;
  hint: string;
  icon: LucideIcon;
  href: string;
}

const COMMANDS: Command[] = [
  ...NAV.map((n) => ({ id: n.href, label: n.label, hint: n.description, icon: n.icon, href: n.href })),
  { id: "/system", label: "Design system", hint: "Tokens, components and states", icon: Palette, href: "/system" },
];

/**
 * ⌘K palette: today it navigates; later it will also run analyses,
 * jump to locations and search imagery — the analyst's fastest path.
 */
export function CommandPalette({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const router = useRouter();
  const [query, setQuery] = React.useState("");
  const [active, setActive] = React.useState(0);

  /** Label matches outrank description matches; prefix matches outrank substrings. */
  const results = React.useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return COMMANDS;
    const score = (c: Command) => {
      const label = c.label.toLowerCase();
      if (label.startsWith(q)) return 0;
      if (label.includes(q)) return 1;
      if (c.hint.toLowerCase().includes(q)) return 2;
      return -1;
    };
    return COMMANDS.map((c) => ({ c, s: score(c) }))
      .filter((x) => x.s >= 0)
      .sort((a, b) => a.s - b.s)
      .map((x) => x.c);
  }, [query]);

  React.useEffect(() => setActive(0), [query, open]);
  React.useEffect(() => {
    if (!open) setQuery("");
  }, [open]);

  const run = (c?: Command) => {
    if (!c) return;
    onOpenChange(false);
    router.push(c.href);
  };

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => (a + 1) % Math.max(results.length, 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => (a - 1 + results.length) % Math.max(results.length, 1)); }
    else if (e.key === "Enter") { e.preventDefault(); run(results[active]); }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title="Command palette" position="top" hideTitle className="max-w-xl overflow-hidden">
        <div className="flex items-center gap-3 border-b border-line px-4">
          <Search aria-hidden className="size-4 text-ink3" />
          <input
            autoFocus
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={onKeyDown}
            role="combobox"
            aria-expanded
            aria-controls="cmd-list"
            aria-activedescendant={results[active] ? `cmd-${results[active].id}` : undefined}
            aria-label="Search commands"
            placeholder="Jump to a page…"
            className="h-12 flex-1 bg-transparent text-body-lg text-ink outline-none placeholder:text-ink3"
          />
          <Kbd>Esc</Kbd>
        </div>
        <ul id="cmd-list" role="listbox" aria-label="Commands" className="max-h-80 overflow-y-auto p-1.5">
          {results.length === 0 && <li className="px-3 py-8 text-center text-body text-ink3">No matches for “{query}”</li>}
          {results.map((c, i) => (
            <li
              key={c.id}
              id={`cmd-${c.id}`}
              role="option"
              aria-selected={i === active}
              onMouseMove={() => setActive(i)}
              onClick={() => run(c)}
              className={cn("flex cursor-pointer items-center gap-3 rounded-control px-3 py-2.5", i === active ? "bg-well text-ink" : "text-ink2")}
            >
              <c.icon aria-hidden className={cn("size-4", i === active ? "text-accent" : "text-ink3")} />
              <span className="text-label">{c.label}</span>
              <span className="truncate text-meta text-ink3">{c.hint}</span>
              {i === active && <CornerDownLeft aria-hidden className="ml-auto size-3.5 text-ink3" />}
            </li>
          ))}
        </ul>
      </DialogContent>
    </Dialog>
  );
}
