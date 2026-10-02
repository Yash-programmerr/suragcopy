"use client";

import * as React from "react";
import { Search, X } from "lucide-react";

import { cn } from "@/lib/cn";
import { Kbd } from "./kbd";

export const inputBase =
  "w-full rounded-control border border-line-strong bg-well text-body text-ink placeholder:text-ink3 transition-[border-color,background-color] duration-150 ease-out hover:border-ink4 focus-visible:border-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/30 disabled:cursor-not-allowed disabled:opacity-50 aria-[invalid=true]:border-danger aria-[invalid=true]:focus-visible:ring-danger/30";

export interface InputProps extends React.InputHTMLAttributes<HTMLInputElement> {
  invalid?: boolean;
  /** Fixed-width digits for coordinates, IDs and numeric entry. */
  numeric?: boolean;
}

export const Input = React.forwardRef<HTMLInputElement, InputProps>(({ className, invalid, numeric, ...props }, ref) => (
  <input
    ref={ref}
    aria-invalid={invalid || undefined}
    className={cn(inputBase, "h-9 px-3", numeric && "font-mono text-meta tabular-nums", className)}
    {...props}
  />
));
Input.displayName = "Input";

/** Label + control + hint/error, wired with correct aria relationships. */
export function Field({
  label,
  hint,
  error,
  htmlFor,
  children,
  className,
}: {
  label: string;
  hint?: string;
  error?: string;
  htmlFor: string;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex flex-col gap-1.5", className)}>
      <label htmlFor={htmlFor} className="text-label text-ink2">
        {label}
      </label>
      {children}
      {error ? (
        <p id={`${htmlFor}-msg`} role="alert" className="text-meta text-danger">
          {error}
        </p>
      ) : hint ? (
        <p id={`${htmlFor}-msg`} className="text-meta text-ink3">
          {hint}
        </p>
      ) : null}
    </div>
  );
}

export interface SearchInputProps extends Omit<React.InputHTMLAttributes<HTMLInputElement>, "onChange" | "value" | "size"> {
  value: string;
  onValueChange: (value: string) => void;
  /** Accessible name (required — there is no visible label). */
  label: string;
  shortcut?: string;
  size?: "md" | "lg";
}

export const SearchInput = React.forwardRef<HTMLInputElement, SearchInputProps>(
  ({ value, onValueChange, label, shortcut, size = "md", className, ...props }, ref) => {
    const inner = React.useRef<HTMLInputElement>(null);
    React.useImperativeHandle(ref, () => inner.current as HTMLInputElement);
    const lg = size === "lg";
    return (
      <div className={cn("relative", className)}>
        <Search aria-hidden className={cn("pointer-events-none absolute top-1/2 -translate-y-1/2 text-ink3", lg ? "left-4 size-[18px]" : "left-3 size-4")} />
        <input
          ref={inner}
          type="search"
          role="searchbox"
          aria-label={label}
          value={value}
          onChange={(e) => onValueChange(e.target.value)}
          className={cn(inputBase, "[&::-webkit-search-cancel-button]:hidden", lg ? "h-14 pl-11 pr-24 text-body-lg" : "h-9 pl-9 pr-16")}
          {...props}
        />
        <div className={cn("absolute top-1/2 flex -translate-y-1/2 items-center gap-1.5", lg ? "right-4" : "right-2.5")}>
          {value ? (
            <button
              type="button"
              aria-label="Clear search"
              onClick={() => {
                onValueChange("");
                inner.current?.focus();
              }}
              className="focus-ring flex size-5 items-center justify-center rounded-chip text-ink3 hover:text-ink"
            >
              <X className="size-3.5" />
            </button>
          ) : (
            shortcut && <Kbd>{shortcut}</Kbd>
          )}
        </div>
      </div>
    );
  }
);
SearchInput.displayName = "SearchInput";
