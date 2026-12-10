import type { Retailer } from "@/api/client";
import { RETAILER_META } from "@/lib/format";
import { cn } from "@/lib/utils";

export function RetailerBadge({
  retailer,
  variant = "plain",
  className,
}: {
  retailer: Retailer;
  variant?: "plain" | "subtle";
  className?: string;
}) {
  const meta = RETAILER_META[retailer];
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 text-xs font-medium text-[var(--ink)]",
        variant === "subtle" && "rounded-sm bg-[var(--ink)]/[0.05] px-1.5 py-0.5",
        className,
      )}
    >
      <span
        className={cn("h-1.5 w-1.5 shrink-0 rounded-full", meta.dotClass)}
        aria-hidden="true"
      />
      {meta.label}
    </span>
  );
}
