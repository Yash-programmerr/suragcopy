"use client";

import * as React from "react";
import { Download, Plus, Search, Trash2 } from "lucide-react";

import { ConfidenceMeter } from "@/components/data/confidence-meter";
import { Readout } from "@/components/data/readout";
import { CoordinateReadout } from "@/components/geo/coordinate-readout";
import { CornerMarks } from "@/components/geo/corner-marks";
import { ScaleBar } from "@/components/geo/scale-bar";
import { PageContainer, PageHeader } from "@/components/shell/page";
import { Badge } from "@/components/ui/badge";
import { Breadcrumb } from "@/components/ui/breadcrumb";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Dialog, DialogClose, DialogContent, DialogFooter, DialogTrigger } from "@/components/ui/dialog";
import { Divider } from "@/components/ui/divider";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { EmptyState } from "@/components/ui/empty-state";
import { ErrorState } from "@/components/ui/error-state";
import { IconButton } from "@/components/ui/icon-button";
import { Field, Input, SearchInput } from "@/components/ui/input";
import { Kbd } from "@/components/ui/kbd";
import { LoadingState } from "@/components/ui/loading";
import { Panel, PanelBody, PanelHeader } from "@/components/ui/panel";
import { SectionHeader } from "@/components/ui/section-header";
import { Select } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { StatusIndicator } from "@/components/ui/status-indicator";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { toast } from "@/components/ui/toast";
import { Tooltip } from "@/components/ui/tooltip";
import { colors, fontSize, radii } from "@/design/tokens";

function Section({ id, title, description, children }: { id: string; title: string; description?: string; children: React.ReactNode }) {
  return (
    <section aria-labelledby={id} className="mb-14">
      <SectionHeader level={2} title={title} description={description} className="mb-5 [&_h2]:text-subhead" />
      <div id={id} className="sr-only" />
      {children}
    </section>
  );
}
const Row = ({ children, className = "" }: { children: React.ReactNode; className?: string }) => (
  <div className={`flex flex-wrap items-center gap-3 ${className}`}>{children}</div>
);

/* Static map so Tailwind's scanner sees every class (no dynamic `text-${k}`). */
const TYPE_CLASS: Record<keyof typeof fontSize, string> = {
  display: "text-display", title: "text-title", heading: "text-heading", subhead: "text-subhead",
  "body-lg": "text-body-lg", body: "text-body", label: "text-label", meta: "text-meta", micro: "text-micro",
};

const SWATCHES: { group: string; items: [string, string, string][] }[] = [
  { group: "Surfaces", items: [["canvas", colors.canvas, "App background"], ["surface", colors.surface, "Panels, cards"], ["raised", colors.raised, "Menus, dialogs"], ["well", colors.well, "Inputs, tracks"], ["line", colors.line, "Hairlines"], ["line-strong", colors.lineStrong, "Control borders"]] },
  { group: "Text", items: [["ink", colors.ink, "Primary"], ["ink2", colors.ink2, "Secondary"], ["ink3", colors.ink3, "Muted"], ["ink4", colors.ink4, "Disabled only"]] },
  { group: "Accent & status", items: [["accent", colors.accent, "Limb blue · action, focus"], ["ok", colors.ok, "Confirmed"], ["warn", colors.warn, "Attention"], ["danger", colors.danger, "Failure, destructive"]] },
  { group: "Data", items: [["data-before", colors.data.before, "Before"], ["data-after", colors.data.after, "After"], ["data-gain", colors.data.gain, "Gain"], ["data-loss", colors.data.loss, "Loss"]] },
];

export default function SystemPage() {
  const [q, setQ] = React.useState("");
  const [sel, setSel] = React.useState("s2");

  return (
    <PageContainer wide>
      <PageHeader title="Design system" description="Tokens, components and states that every SURAG screen is built from. Reference for engineers and designers." />

      <Section id="color" title="Color" description="A blue-green graphite base, one accent, and status colors that only ever mean something.">
        <div className="space-y-6">
          {SWATCHES.map((g) => (
            <div key={g.group}>
              <p className="mb-2 text-meta text-ink3">{g.group}</p>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
                {g.items.map(([name, hex, note]) => (
                  <div key={name} className="overflow-hidden rounded-panel border border-line">
                    <div className="h-14" style={{ background: hex }} />
                    <div className="bg-surface px-3 py-2">
                      <p className="text-label text-ink">{name}</p>
                      <p className="coord">{hex}</p>
                      <p className="mt-0.5 truncate text-micro text-ink3">{note}</p>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          ))}
          <div>
            <p className="mb-2 text-meta text-ink3">Sequential ramp · density, confidence, similarity</p>
            <div className="flex h-8 max-w-md overflow-hidden rounded-control">
              {colors.data.ramp.map((c) => <span key={c} className="flex-1" style={{ background: c }} />)}
            </div>
          </div>
        </div>
      </Section>

      <Section id="type" title="Typography" description="Instrument Sans for interface and display; JetBrains Mono only for coordinates, identifiers and telemetry.">
        <Card className="divide-y divide-line">
          {(Object.keys(fontSize) as (keyof typeof fontSize)[]).map((k) => (
            <div key={k} className="flex flex-wrap items-baseline gap-x-6 gap-y-1 px-5 py-3">
              <span className="coord w-28 shrink-0">{k}</span>
              <span className={`${TYPE_CLASS[k]} text-ink`}>{k === "display" ? "Find what changed" : "Sentinel-2 acquisition, 12 March 2026"}</span>
            </div>
          ))}
          <div className="flex flex-wrap items-baseline gap-x-6 px-5 py-3">
            <span className="coord w-28 shrink-0">mono / coord</span>
            <span className="coord text-body">19.0760°N  72.8777°E  ·  T43QCC_20260312</span>
          </div>
        </Card>
        <p className="mt-3 text-meta text-ink3">Radii: chip {radii.chip} · control {radii.control} · panel {radii.panel}</p>
      </Section>

      <Section id="actions" title="Buttons">
        <Row>
          <Button variant="primary">Run analysis</Button>
          <Button>Save</Button>
          <Button variant="ghost">Cancel</Button>
          <Button variant="danger" leadingIcon={<Trash2 className="size-3.5" />}>Delete area</Button>
          <Button variant="primary" loading>Running</Button>
          <Button disabled>Disabled</Button>
        </Row>
        <Row className="mt-4">
          <Button size="sm">Small</Button>
          <Button size="md">Medium</Button>
          <Button size="lg" variant="primary">Large</Button>
          <IconButton label="Add area" variant="secondary"><Plus /></IconButton>
          <IconButton label="Download"><Download /></IconButton>
          <IconButton label="Pressed state" aria-pressed variant="secondary"><Search /></IconButton>
        </Row>
      </Section>

      <Section id="forms" title="Inputs">
        <div className="grid max-w-3xl gap-5 sm:grid-cols-2">
          <Field label="Area name" htmlFor="f1" hint="Shown in investigations and exports."><Input id="f1" placeholder="Mumbai coastal strip" /></Field>
          <Field label="Latitude" htmlFor="f2" error="Latitude must be between −90 and 90."><Input id="f2" numeric invalid defaultValue="120.4" aria-describedby="f2-msg" /></Field>
          <Field label="Search" htmlFor="f3"><SearchInput label="Search" value={q} onValueChange={setQ} placeholder="Search locations" shortcut="/" id="f3" /></Field>
          <Field label="Sensor" htmlFor="f4">
            <Select id="f4" value={sel} onValueChange={setSel} options={[{ value: "s2", label: "Sentinel-2", meta: "10 m" }, { value: "l9", label: "Landsat 9", meta: "30 m" }]} />
          </Field>
        </div>
      </Section>

      <Section id="status" title="Badges and status">
        <Row><Badge>Neutral</Badge><Badge tone="accent">Sentinel-2</Badge><Badge tone="ok" dot>Verified</Badge><Badge tone="warn" dot>Needs review</Badge><Badge tone="danger" dot>Failed</Badge><Badge tone="before">Before</Badge><Badge tone="after">After</Badge></Row>
        <Row className="mt-4 gap-6"><StatusIndicator status="live" label="Backend online" /><StatusIndicator status="pending" label="Processing" /><StatusIndicator status="warn" label="Degraded" /><StatusIndicator status="danger" label="Offline" /><StatusIndicator status="idle" label="Idle" /></Row>
      </Section>

      <Section id="nav" title="Navigation components">
        <Breadcrumb items={[{ label: "Investigations", href: "/investigations" }, { label: "Mundra port", href: "/investigations" }, { label: "Change review" }]} />
        <Tabs defaultValue="a" className="mt-6 max-w-md">
          <TabsList className="px-0"><TabsTrigger value="a" count={12}>Locations</TabsTrigger><TabsTrigger value="b" count={3}>Changes</TabsTrigger><TabsTrigger value="c">Evidence</TabsTrigger></TabsList>
          <TabsContent value="a" className="pt-4 text-body text-ink2">Tab panels fade in over 160ms.</TabsContent>
          <TabsContent value="b" className="pt-4 text-body text-ink2">The active underline draws from the left.</TabsContent>
          <TabsContent value="c" className="pt-4 text-body text-ink2">Keyboard: arrow keys move between tabs.</TabsContent>
        </Tabs>
        <Row className="mt-6"><span className="text-meta text-ink3">Shortcuts</span><Kbd>⌘K</Kbd><Kbd>[</Kbd><Kbd>Esc</Kbd></Row>
        <Divider className="my-6 max-w-md" label="Divider with label" />
      </Section>

      <Section id="overlays" title="Overlays and feedback">
        <Row>
          <Tooltip content="Draw area" shortcut="A"><Button>Hover for tooltip</Button></Tooltip>
          <DropdownMenu>
            <DropdownMenuTrigger asChild><Button>Dropdown</Button></DropdownMenuTrigger>
            <DropdownMenuContent align="start">
              <DropdownMenuItem icon={<Download />} shortcut="⌘E">Export findings</DropdownMenuItem>
              <DropdownMenuItem icon={<Plus />}>Add to investigation</DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuItem icon={<Trash2 />}>Delete</DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
          <Dialog>
            <DialogTrigger asChild><Button>Dialog</Button></DialogTrigger>
            <DialogContent title="Delete this area?" description="The area and its saved comparisons will be removed. Findings already exported are not affected.">
              <DialogFooter>
                <DialogClose asChild><Button variant="ghost">Keep area</Button></DialogClose>
                <DialogClose asChild><Button variant="danger">Delete area</Button></DialogClose>
              </DialogFooter>
            </DialogContent>
          </Dialog>
          <Button onClick={() => toast({ title: "Area saved", description: "Added to Mumbai coastal strip.", tone: "success" })}>Success toast</Button>
          <Button onClick={() => toast({ title: "Cloud cover is high", description: "3 of 8 scenes exceed 40%.", tone: "warning" })}>Warning toast</Button>
        </Row>
      </Section>

      <Section id="states" title="Loading, empty and error">
        <div className="grid gap-4 lg:grid-cols-3">
          <Card className="p-5"><LoadingState label="Searching acquisitions" /><div className="mt-5 space-y-2.5"><Skeleton className="h-3 w-3/4" /><Skeleton className="h-3 w-1/2" /><Skeleton className="aspect-[16/9] w-full" /></div></Card>
          <Card><EmptyState title="No findings" description="Run an analysis to see what changed in this area." action={<Button>Run analysis</Button>} /></Card>
          <ErrorState title="Search failed" description="The imagery index didn’t respond. Try again in a moment." detail="GET /api/v1/search → 503" action={<Button>Retry search</Button>} />
        </div>
      </Section>

      <Section id="geo" title="Geospatial and data primitives" description="Rules for scores, metadata, coordinates and evidence frames. Scores use the sequential ramp, never red/green.">
        <div className="grid gap-4 lg:grid-cols-2">
          <Panel>
            <PanelHeader title="Finding 04" meta="Sentinel-2 · 12 Mar 2026" actions={<Badge tone="ok" dot>Verified</Badge>} />
            <PanelBody className="space-y-5">
              <dl className="grid grid-cols-3 gap-4"><Readout label="Change area" value="4.2" unit="ha" /><Readout label="Cloud cover" value="6" unit="%" /><Readout label="Resolution" value="10" unit="m" /></dl>
              <div className="space-y-3"><ConfidenceMeter label="Similarity" value={0.87} /><ConfidenceMeter label="Change" value={0.62} /><ConfidenceMeter label="Cloud-free" value={0.31} /></div>
            </PanelBody>
          </Panel>
          <Panel>
            <PanelHeader title="Evidence frame" meta="Before / after" />
            <PanelBody>
              <div className="grid grid-cols-2 gap-3">
                {(["before", "after"] as const).map((k) => (
                  <div key={k}>
                    <CornerMarks tone={k === "after" ? "warn" : "accent"} className="p-1.5"><div className="aspect-[4/3] rounded-[2px] bg-gradient-to-br from-data-ramp-2 to-data-ramp-1" /></CornerMarks>
                    <p className="mt-2 text-meta text-ink2">{k === "before" ? "12 Mar 2026" : "24 Sep 2026"}</p>
                  </div>
                ))}
              </div>
              <div className="mt-5 flex items-end gap-4"><CoordinateReadout lat={19.076} lon={72.8777} /><ScaleBar /></div>
            </PanelBody>
          </Panel>
        </div>
      </Section>
    </PageContainer>
  );
}
