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
    <Badge className={cn(meta.badgeClass, className)}>{meta.label}</Badge>
  );
}
