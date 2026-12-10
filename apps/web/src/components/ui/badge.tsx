import { cva, type VariantProps } from "class-variance-authority";
import type { HTMLAttributes } from "react";

import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex items-center rounded-md px-2 py-0.5 text-[11px] font-medium leading-4",
  {
    variants: {
      variant: {
        neutral: "bg-[#F6F6F4] text-[#4B5563]",
        positive: "bg-emerald-50/80 text-[#065F46]",
        warning: "bg-amber-50/80 text-[#92400E]",
        danger: "bg-rose-50/80 text-rose-700",
        subtle: "bg-transparent px-0 py-0 text-[#6B7280]",
      },
    },
    defaultVariants: {
      variant: "neutral",
    },
  },
);

export type BadgeProps = HTMLAttributes<HTMLSpanElement> &
  VariantProps<typeof badgeVariants>;

export function Badge({ className, variant, ...props }: BadgeProps) {
  return (
    <span className={cn(badgeVariants({ variant }), className)} {...props} />
  );
}
