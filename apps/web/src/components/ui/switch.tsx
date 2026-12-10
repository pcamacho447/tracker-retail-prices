import { Switch } from "@base-ui/react/switch";

import { cn } from "@/lib/utils";

type ToggleSwitchProps = {
  checked: boolean;
  onCheckedChange: (checked: boolean) => void;
  id?: string;
  ariaLabel?: string;
};

export function ToggleSwitch({
  checked,
  onCheckedChange,
  id,
  ariaLabel,
}: ToggleSwitchProps) {
  return (
    <Switch.Root
      id={id}
      aria-label={ariaLabel}
      checked={checked}
      onCheckedChange={onCheckedChange}
      className={cn(
        "relative inline-flex h-6 w-11 shrink-0 cursor-pointer items-center rounded-full border border-[var(--hairline-strong)] transition-colors",
        checked ? "border-[var(--ink)] bg-[var(--ink)]" : "bg-[var(--surface-subtle)]",
      )}
    >
      <Switch.Thumb
        className={cn(
          "pointer-events-none block h-4 w-4 rounded-full bg-[var(--canvas)] transition-transform",
          checked ? "translate-x-5" : "translate-x-0.5",
        )}
      />
    </Switch.Root>
  );
}
