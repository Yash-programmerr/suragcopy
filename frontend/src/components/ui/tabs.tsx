"use client";

import * as React from "react";
import * as TabsPrimitive from "@radix-ui/react-tabs";

import { cn } from "@/lib/cn";

export const Tabs = TabsPrimitive.Root;

export const TabsList = React.forwardRef<HTMLDivElement, React.ComponentPropsWithoutRef<typeof TabsPrimitive.List>>(
  ({ className, ...props }, ref) => (
    <TabsPrimitive.List ref={ref} className={cn("flex items-center gap-5 border-b border-line px-4", className)} {...props} />
  )
);
TabsList.displayName = "TabsList";

export const TabsTrigger = React.forwardRef<HTMLButtonElement, React.ComponentPropsWithoutRef<typeof TabsPrimitive.Trigger> & { count?: number }>(
  ({ className, children, count, ...props }, ref) => (
    <TabsPrimitive.Trigger
      ref={ref}
      className={cn(
        "focus-ring-inset relative flex h-10 items-center gap-1.5 text-label text-ink3 transition-colors duration-150 hover:text-ink data-[state=active]:text-ink",
        "after:absolute after:inset-x-0 after:-bottom-px after:h-px after:origin-left after:scale-x-0 after:bg-accent after:transition-transform after:duration-200 after:ease-out data-[state=active]:after:scale-x-100",
        className
      )}
      {...props}
    >
      {children}
      {count !== undefined && <span className="num rounded-chip bg-well px-1 text-micro text-ink3">{count}</span>}
    </TabsPrimitive.Trigger>
  )
);
TabsTrigger.displayName = "TabsTrigger";

export const TabsContent = React.forwardRef<HTMLDivElement, React.ComponentPropsWithoutRef<typeof TabsPrimitive.Content>>(
  ({ className, ...props }, ref) => (
    <TabsPrimitive.Content ref={ref} className={cn("focus-ring outline-none data-[state=active]:animate-fade-in", className)} {...props} />
  )
);
TabsContent.displayName = "TabsContent";
