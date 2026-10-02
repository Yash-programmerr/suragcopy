"use client";

import * as React from "react";
import * as ToastPrimitive from "@radix-ui/react-toast";
import { AlertTriangle, CheckCircle2, Info, X, XCircle } from "lucide-react";

import { cn } from "@/lib/cn";

type Tone = "info" | "success" | "warning" | "danger";
interface ToastItem {
  id: number;
  title: string;
  description?: string;
  tone: Tone;
}

/* Tiny external store so `toast()` can be called from anywhere. */
let items: ToastItem[] = [];
let counter = 0;
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((l) => l());

export function toast(input: { title: string; description?: string; tone?: Tone }) {
  items = [...items, { id: ++counter, tone: input.tone ?? "info", title: input.title, description: input.description }];
  emit();
}
const dismiss = (id: number) => {
  items = items.filter((t) => t.id !== id);
  emit();
};

const icons = { info: Info, success: CheckCircle2, warning: AlertTriangle, danger: XCircle } as const;
const iconTone = { info: "text-accent", success: "text-ok", warning: "text-warn", danger: "text-danger" } as const;

export function Toaster() {
  const list = React.useSyncExternalStore(
    (cb) => (listeners.add(cb), () => listeners.delete(cb)),
    () => items,
    () => items
  );
  return (
    <ToastPrimitive.Provider swipeDirection="right" duration={5000} label="Notifications">
      {list.map((t) => {
        const Icon = icons[t.tone];
        return (
          <ToastPrimitive.Root
            key={t.id}
            onOpenChange={(open) => !open && dismiss(t.id)}
            className={cn(
              "flex items-start gap-3 rounded-panel border border-line-strong bg-raised p-3.5 shadow-float",
              "data-[state=open]:animate-toast-in data-[state=closed]:animate-toast-out"
            )}
          >
            <Icon aria-hidden className={cn("mt-0.5 size-4 shrink-0", iconTone[t.tone])} />
            <div className="min-w-0 flex-1">
              <ToastPrimitive.Title className="text-label text-ink">{t.title}</ToastPrimitive.Title>
              {t.description && <ToastPrimitive.Description className="mt-0.5 text-meta text-ink2">{t.description}</ToastPrimitive.Description>}
            </div>
            <ToastPrimitive.Close aria-label="Dismiss notification" className="focus-ring -m-1 rounded-chip p-1 text-ink3 hover:text-ink">
              <X className="size-3.5" />
            </ToastPrimitive.Close>
          </ToastPrimitive.Root>
        );
      })}
      <ToastPrimitive.Viewport className="fixed bottom-tabbar right-0 z-[90] m-0 flex w-full max-w-sm list-none flex-col gap-2 p-4 outline-none lg:bottom-0" />
    </ToastPrimitive.Provider>
  );
}
