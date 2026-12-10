import type { Retailer } from "@/api/client";
import { Badge } from "@/components/ui/badge";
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
    <Badge className={cn("rounded-full", meta.badgeClass, className)}>
      <span
        className={cn("mr-1.5 h-2 w-2 rounded-full shrink-0", meta.dotClass)}
        aria-hidden="true"
      />
      {meta.label}
    </Badge>
  );
}
