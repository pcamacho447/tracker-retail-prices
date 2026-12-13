import { useEffect, useRef } from "react";

import { cn } from "@/lib/utils";

export type AdSlotVariant = "in-feed" | "sidebar" | "mid-detail" | "post-list";

export type AdSlotProps = {
  slotId: string;
  variant: AdSlotVariant;
  className?: string;
};

const VARIANT_CLASSES: Record<AdSlotVariant, string> = {
  "in-feed": "flex min-h-[100px] lg:min-h-[90px] w-full flex-col items-center justify-center",
  sidebar: "hidden lg:flex min-h-[250px] w-full flex-col items-center justify-center",
  "mid-detail": "flex min-h-[250px] lg:min-h-[90px] w-full flex-col items-center justify-center",
  "post-list": "flex min-h-[100px] lg:min-h-[90px] w-full flex-col items-center justify-center",
};

export function AdSlot({ slotId, variant, className }: AdSlotProps) {
  const isEnabled = import.meta.env.VITE_ADSENSE_ENABLED === "true";
  const adClient = (import.meta.env.VITE_ADSENSE_CLIENT ?? "").trim();
  const isPreview = import.meta.env.VITE_ADSENSE_PREVIEW === "true";
  const isRealAd = isEnabled && adClient.length > 0;
  const pushedRef = useRef(false);

  useEffect(() => {
    if (!isRealAd || pushedRef.current) return;
    pushedRef.current = true;
    try {
      const queue = (window.adsbygoogle = window.adsbygoogle || []);
      queue.push({});
    } catch {
      // AdSense script not loaded or blocked
    }
  }, [isRealAd, slotId]);

  if (!isRealAd && !isPreview) {
    return null;
  }

  return (
    <aside
      aria-label="Publicidad"
      data-ad-slot-variant={variant}
      className={cn(
        "border-y border-[var(--hairline)] py-3",
        VARIANT_CLASSES[!isRealAd && variant === "mid-detail" ? "in-feed" : variant],
        className,
      )}
    >
      <span className="text-[10px] font-medium uppercase tracking-[0.14em] text-[var(--ink-muted)]">
        Publicidad
      </span>
      {isRealAd ? (
        <ins
          className="adsbygoogle"
          style={{ display: "block", width: "100%" }}
          data-ad-client={adClient}
          data-ad-slot={slotId}
          data-ad-format="auto"
          data-full-width-responsive="true"
        />
      ) : null}
    </aside>
  );
}
