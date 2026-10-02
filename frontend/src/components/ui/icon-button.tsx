import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";

import { cn } from "@/lib/cn";
import { Tooltip } from "./tooltip";

const iconButtonVariants = cva(
  "focus-ring inline-flex shrink-0 items-center justify-center rounded-control transition-[background-color,border-color,color,transform] duration-150 ease-out active:translate-y-px disabled:pointer-events-none disabled:opacity-45",
  {
    variants: {
      variant: {
        ghost: "text-ink2 hover:bg-raised hover:text-ink aria-pressed:bg-accent/15 aria-pressed:text-accent",
        secondary: "border border-line-strong bg-raised text-ink2 hover:border-ink4 hover:text-ink aria-pressed:border-accent/50 aria-pressed:bg-accent/15 aria-pressed:text-accent",
      },
      size: { sm: "size-7 [&_svg]:size-3.5", md: "size-8 [&_svg]:size-4", lg: "size-10 [&_svg]:size-[18px]" },
    },
    defaultVariants: { variant: "ghost", size: "md" },
  }
);

export interface IconButtonProps
  extends Omit<React.ButtonHTMLAttributes<HTMLButtonElement>, "aria-label">,
    VariantProps<typeof iconButtonVariants> {
  /** Required: names the action for screen readers and the tooltip. */
  label: string;
  shortcut?: string;
  tooltipSide?: "top" | "right" | "bottom" | "left";
}

export const IconButton = React.forwardRef<HTMLButtonElement, IconButtonProps>(
  ({ label, shortcut, tooltipSide, className, variant, size, type = "button", ...props }, ref) => (
    <Tooltip content={label} shortcut={shortcut} side={tooltipSide}>
      <button ref={ref} type={type} aria-label={label} className={cn(iconButtonVariants({ variant, size }), className)} {...props} />
    </Tooltip>
  )
);
IconButton.displayName = "IconButton";
