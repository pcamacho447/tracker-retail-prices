import type { Retailer } from "@/api/client";
import { RETAILER_META } from "@/lib/format";
import { cn } from "@/lib/utils";

export function RetailerBadge({
  retailer,
  className,
}: {
  retailer: Retailer;
  className?: string;
}) {
  const meta = RETAILER_META[retailer];
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 text-xs font-medium text-[#111827]",
        className,
      )}
    >
      <span
        className={cn("h-[7px] w-[7px] shrink-0 rounded-full", meta.dotClass)}
        aria-hidden="true"
      />
      <span>{meta.label}</span>
    </span>
  );
}
