"use client";

import * as React from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { X } from "lucide-react";

import { cn } from "@/lib/cn";
import { IconButton } from "./icon-button";

export const Dialog = DialogPrimitive.Root;
export const DialogTrigger = DialogPrimitive.Trigger;
export const DialogClose = DialogPrimitive.Close;

export function DialogContent({
  title,
  description,
  children,
  className,
  hideTitle,
  position = "center",
}: {
  title: string;
  description?: string;
  children: React.ReactNode;
  className?: string;
  /** Keep the title for screen readers but hide it visually (e.g. command palette). */
  hideTitle?: boolean;
  position?: "center" | "top";
}) {
  return (
    <DialogPrimitive.Portal>
      <DialogPrimitive.Overlay className="fixed inset-0 z-[60] bg-canvas/70 backdrop-blur-[2px] data-[state=open]:animate-fade-in data-[state=closed]:animate-fade-out" />
      <DialogPrimitive.Content
        className={cn(
          "fixed left-1/2 z-[61] w-[calc(100vw-2rem)] max-w-lg -translate-x-1/2 rounded-panel border border-line-strong bg-raised shadow-float outline-none",
          "data-[state=open]:animate-pop-in data-[state=closed]:animate-pop-out",
          position === "center" ? "top-1/2 -translate-y-1/2" : "top-[12vh]",
          className
        )}
      >
        <div className={cn(hideTitle ? "sr-only" : "flex items-start justify-between gap-4 border-b border-line px-5 py-4")}>
          <div>
            <DialogPrimitive.Title className="text-subhead text-ink">{title}</DialogPrimitive.Title>
            {description ? (
              <DialogPrimitive.Description className="mt-1 text-body text-ink2">{description}</DialogPrimitive.Description>
            ) : (
              <DialogPrimitive.Description className="sr-only">{title}</DialogPrimitive.Description>
            )}
          </div>
          {!hideTitle && (
            <DialogPrimitive.Close asChild>
              <IconButton label="Close" size="sm">
                <X />
              </IconButton>
            </DialogPrimitive.Close>
          )}
        </div>
        {children}
      </DialogPrimitive.Content>
    </DialogPrimitive.Portal>
  );
}

export function DialogFooter({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("flex items-center justify-end gap-2 border-t border-line px-5 py-3.5", className)} {...props} />;
}
