import { Popover } from "@base-ui/react/popover";
import { Info } from "lucide-react";

import { cn } from "@/lib/utils";

type InfoPopoverProps = {
  label: string;
  children: React.ReactNode;
  className?: string;
};

export function InfoPopover({ label, children, className }: InfoPopoverProps) {
  return (
    <Popover.Root>
      <Popover.Trigger
        aria-label={label}
        className={cn(
          "inline-flex min-h-11 min-w-11 items-center justify-center rounded-md text-[var(--ink-muted)] hover:text-[var(--ink)] cursor-pointer",
          className,
        )}
      >
        <Info className="h-4 w-4" aria-hidden="true" />
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Positioner sideOffset={6} className="z-50">
          <Popover.Popup className="max-w-xs rounded-md border border-[var(--hairline-strong)] bg-[var(--surface-elevated)] p-3 text-xs leading-relaxed text-[var(--ink)] shadow-sm">
            {children}
          </Popover.Popup>
        </Popover.Positioner>
      </Popover.Portal>
    </Popover.Root>
  );
}
