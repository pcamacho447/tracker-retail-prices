import { Dialog } from "@base-ui/react/dialog";
import { X } from "lucide-react";

type FilterDrawerProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  children: React.ReactNode;
};

export function FilterDrawer({ open, onOpenChange, title, children }: FilterDrawerProps) {
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Backdrop className="fixed inset-0 z-40 bg-neutral-900/35" />
        <Dialog.Popup className="fixed inset-y-0 left-0 z-50 flex w-full max-w-xs flex-col bg-white shadow-xl">
          <div className="flex items-center justify-between border-b border-neutral-200/70 px-4 py-3">
            <Dialog.Title className="text-base font-semibold text-[#111827]">
              {title}
            </Dialog.Title>
            <Dialog.Close
              aria-label="Cerrar filtros"
              className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-lg text-[#6B7280] hover:bg-neutral-100 hover:text-[#111827] cursor-pointer"
            >
              <X className="h-5 w-5" aria-hidden="true" />
            </Dialog.Close>
          </div>
          <div className="flex-1 overflow-y-auto p-4">{children}</div>
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
