"use client";

import * as React from "react";
import * as M from "@radix-ui/react-dropdown-menu";

import { cn } from "@/lib/cn";

export const DropdownMenu = M.Root;
export const DropdownMenuTrigger = M.Trigger;

export function DropdownMenuContent({ className, align = "end", ...props }: React.ComponentPropsWithoutRef<typeof M.Content>) {
  return (
    <M.Portal>
      <M.Content
        align={align}
        sideOffset={8}
        className={cn(
          "z-[70] min-w-56 rounded-panel border border-line-strong bg-raised p-1 shadow-pop",
          "data-[state=open]:animate-pop-in data-[state=closed]:animate-pop-out",
          className
        )}
        {...props}
      />
    </M.Portal>
  );
}

export function DropdownMenuItem({
  className,
  icon,
  shortcut,
  children,
  ...props
}: React.ComponentPropsWithoutRef<typeof M.Item> & { icon?: React.ReactNode; shortcut?: string }) {
  return (
    <M.Item
      className={cn(
        "flex cursor-pointer select-none items-center gap-2.5 rounded-control px-2.5 py-1.5 text-body text-ink2 outline-none data-[disabled]:pointer-events-none data-[highlighted]:bg-well data-[highlighted]:text-ink data-[disabled]:opacity-45 [&_svg]:size-4 [&_svg]:text-ink3",
        className
      )}
      {...props}
    >
      {icon}
      <span className="flex-1">{children}</span>
      {shortcut && <span className="text-meta text-ink3">{shortcut}</span>}
    </M.Item>
  );
}

export const DropdownMenuLabel = ({ className, ...props }: React.ComponentPropsWithoutRef<typeof M.Label>) => (
  <M.Label className={cn("px-2.5 py-1.5 text-meta text-ink3", className)} {...props} />
);
export const DropdownMenuSeparator = ({ className, ...props }: React.ComponentPropsWithoutRef<typeof M.Separator>) => (
  <M.Separator className={cn("-mx-1 my-1 h-px bg-line", className)} {...props} />
);
