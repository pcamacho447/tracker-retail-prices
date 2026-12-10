import type { HTMLAttributes } from "react";

import { cn } from "@/lib/utils";

export function Badge({
  className,
  ...props
}: HTMLAttributes<HTMLSpanElement>) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 text-xs font-medium leading-none text-[var(--ink-muted)]",
        className,
      )}
      {...props}
    />
  );
}
