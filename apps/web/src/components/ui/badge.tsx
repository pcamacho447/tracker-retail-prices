import type { HTMLAttributes } from "react";

import { cn } from "@/lib/utils";

type BadgeProps = HTMLAttributes<HTMLSpanElement> & {
  variant?: "neutral" | "accent";
};

export function Badge({
  className,
  variant = "neutral",
  ...props
}: BadgeProps) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 text-xs leading-none",
        variant === "accent"
          ? "font-mono-num rounded-xs border border-accent-border bg-accent px-1.5 py-0.5 font-semibold text-accent-ink"
          : "font-medium text-muted",
        className,
      )}
      {...props}
    />
  );
}
