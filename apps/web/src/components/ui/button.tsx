import { cva, type VariantProps } from "class-variance-authority";
import type { ButtonHTMLAttributes } from "react";

import { cn } from "@/lib/utils";

const buttonVariants = cva(
  "inline-flex items-center justify-center gap-2 rounded-sm font-medium transition-colors disabled:pointer-events-none disabled:opacity-50 cursor-pointer",
  {
    variants: {
      variant: {
        primary:
          "border border-accent-border bg-accent text-accent-ink hover:border-ink hover:bg-accent-surface",
        secondary:
          "bg-transparent text-[var(--ink)] border border-[var(--hairline-strong)] hover:bg-[var(--surface-subtle)]",
        ghost:
          "bg-transparent text-[var(--ink-muted)] hover:text-[var(--ink)] hover:bg-[var(--surface-subtle)]",
        danger: "bg-[var(--bad)] text-white hover:opacity-90",
      },
      size: {
        sm: "min-h-9 px-3 text-xs sm:text-sm",
        md: "min-h-10 px-4 text-sm",
        icon: "min-h-10 min-w-10 p-2",
      },
    },
    defaultVariants: {
      variant: "primary",
      size: "md",
    },
  },
);

export type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> &
  VariantProps<typeof buttonVariants>;

export function Button({ className, variant, size, type = "button", ...props }: ButtonProps) {
  return (
    <button
      type={type}
      className={cn(buttonVariants({ variant, size }), className)}
      {...props}
    />
  );
}
