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
          "inline-flex min-h-11 min-w-11 items-center justify-center rounded-full text-[#475569] hover:bg-slate-100 hover:text-[#0F172A] cursor-pointer",
          className,
        )}
      >
        <Info className="h-4 w-4" aria-hidden="true" />
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Positioner sideOffset={6} className="z-50">
          <Popover.Popup className="max-w-xs rounded-lg border border-slate-200 bg-white p-3 text-xs leading-relaxed text-[#0F172A] shadow-lg">
            {children}
          </Popover.Popup>
        </Popover.Positioner>
      </Popover.Portal>
    </Popover.Root>
  );
}
