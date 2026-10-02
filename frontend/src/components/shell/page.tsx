import { SectionHeader } from "@/components/ui/section-header";
import { cn } from "@/lib/cn";

/** Standard scrolling page. Use <Workspace> instead for map-centred screens. */
export function PageContainer({ children, className, wide }: { children: React.ReactNode; className?: string; wide?: boolean }) {
  return <div className={cn("mx-auto w-full px-4 py-8 md:px-8 md:py-10", wide ? "max-w-[1440px]" : "max-w-[1120px]", className)}>{children}</div>;
}

export function PageHeader(props: { title: string; description?: string; actions?: React.ReactNode }) {
  return <SectionHeader level={1} {...props} className="mb-8" />;
}
