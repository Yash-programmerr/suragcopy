"use client";

import * as React from "react";
import * as SelectPrimitive from "@radix-ui/react-select";
import { Check, ChevronDown } from "lucide-react";

import { cn } from "@/lib/cn";
import { inputBase } from "./input";

export interface SelectOption {
  value: string;
  label: string;
  /** Secondary text, right-aligned in the list (e.g. resolution). */
  meta?: string;
}

interface SelectProps {
  id?: string;
  value?: string;
  onValueChange?: (value: string) => void;
  options: SelectOption[];
  placeholder?: string;
  "aria-label"?: string;
  disabled?: boolean;
  className?: string;
}

export function Select({ id, value, onValueChange, options, placeholder = "Select…", disabled, className, ...aria }: SelectProps) {
  return (
    <SelectPrimitive.Root value={value} onValueChange={onValueChange} disabled={disabled}>
      <SelectPrimitive.Trigger id={id} aria-label={aria["aria-label"]} className={cn(inputBase, "flex h-9 items-center justify-between gap-2 px-3 text-left data-[placeholder]:text-ink3", className)}>
        <SelectPrimitive.Value placeholder={placeholder} />
        <SelectPrimitive.Icon>
          <ChevronDown aria-hidden className="size-4 text-ink3" />
        </SelectPrimitive.Icon>
      </SelectPrimitive.Trigger>
      <SelectPrimitive.Portal>
        <SelectPrimitive.Content
          position="popper"
          sideOffset={6}
          className="z-[70] max-h-72 min-w-[var(--radix-select-trigger-width)] overflow-hidden rounded-panel border border-line-strong bg-raised p-1 shadow-pop data-[state=open]:animate-pop-in data-[state=closed]:animate-pop-out"
        >
          <SelectPrimitive.Viewport>
            {options.map((o) => (
              <SelectPrimitive.Item
                key={o.value}
                value={o.value}
                className="relative flex cursor-pointer select-none items-center gap-2 rounded-control py-1.5 pl-7 pr-2.5 text-body text-ink2 outline-none data-[highlighted]:bg-well data-[highlighted]:text-ink data-[state=checked]:text-ink"
              >
                <SelectPrimitive.ItemIndicator className="absolute left-2">
                  <Check className="size-3.5 text-accent" />
                </SelectPrimitive.ItemIndicator>
                <SelectPrimitive.ItemText>{o.label}</SelectPrimitive.ItemText>
                {o.meta && <span className="ml-auto pl-4 font-mono text-micro text-ink3">{o.meta}</span>}
              </SelectPrimitive.Item>
            ))}
          </SelectPrimitive.Viewport>
        </SelectPrimitive.Content>
      </SelectPrimitive.Portal>
    </SelectPrimitive.Root>
  );
}
