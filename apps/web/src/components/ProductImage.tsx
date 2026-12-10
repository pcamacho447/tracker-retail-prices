import { useMemo, useState } from "react";

import { cn } from "@/lib/utils";

type ProductImageProps = {
  src?: string | null;
  fallbackUrls?: string[];
  departmentSlug?: string;
  alt: string;
  className?: string;
};

export function ProductImage({
  src,
  fallbackUrls = [],
  departmentSlug: _departmentSlug = "otros",
  alt,
  className,
}: ProductImageProps) {
  const candidates = useMemo(() => {
    const raw = [src, ...fallbackUrls].filter(
      (u): u is string => typeof u === "string" && u.trim().length > 0,
    );
    return Array.from(new Set(raw));
  }, [src, fallbackUrls]);

  const [index, setIndex] = useState(0);
  const currentUrl = candidates[index];

  if (!currentUrl) {
    return (
      <div
        role="img"
        aria-label={alt}
        className={cn(
          "flex aspect-square items-center justify-center rounded-md bg-[var(--surface-subtle)] p-4",
          className,
        )}
      >
        <svg
          viewBox="0 0 80 80"
          className="h-full w-full max-h-14 max-w-14 text-[var(--ink-muted)]"
          aria-hidden="true"
        >
          <path
            d="M24 32h32l-3 24H27L24 32zm8-6a8 8 0 0 1 16 0"
            fill="none"
            stroke="currentColor"
            strokeWidth="2.5"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </div>
    );
  }

  return (
    <div
      className={cn(
        "flex aspect-square items-center justify-center overflow-hidden rounded-md bg-[var(--surface-subtle)] p-4",
        className,
      )}
    >
      <img
        src={currentUrl}
        alt={alt}
        referrerPolicy="no-referrer"
        loading="lazy"
        onError={() => setIndex((prev) => prev + 1)}
        className="h-full w-full object-contain mix-blend-multiply"
      />
    </div>
  );
}
