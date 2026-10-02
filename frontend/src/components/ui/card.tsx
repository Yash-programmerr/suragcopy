import * as React from "react";

import { cn } from "@/lib/cn";

/**
 * Card: a plain, bordered surface for page-level content.
 * Use `interactive` only when the whole card is a link or button.
 */
export const Card = React.forwardRef<HTMLDivElement, React.HTMLAttributes<HTMLDivElement> & { interactive?: boolean }>(
  ({ className, interactive, ...props }, ref) => (
    <div
      ref={ref}
      className={cn(
        "rounded-panel border border-line bg-surface",
        interactive && "transition-[border-color,background-color] duration-150 ease-out hover:border-line-strong hover:bg-raised/50",
        className
      )}
      {...props}
    />
  )
);
Card.displayName = "Card";
