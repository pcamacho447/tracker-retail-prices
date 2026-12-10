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
          "inline-flex min-h-11 min-w-11 items-center justify-center rounded-full text-[#6B7280] transition-colors hover:bg-neutral-100 hover:text-[#111827] cursor-pointer",
          className,
        )}
      >
        <Info className="h-3.5 w-3.5" aria-hidden="true" />
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Positioner sideOffset={6} className="z-50">
          <Popover.Popup className="max-w-xs rounded-xl border border-neutral-200/80 bg-white p-3 text-xs leading-relaxed text-[#111827] shadow-md">
            {children}
          </Popover.Popup>
        </Popover.Positioner>
      </Popover.Portal>
    </Popover.Root>
  );
}
