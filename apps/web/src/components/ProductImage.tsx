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
          "flex aspect-square items-center justify-center rounded-2xl bg-[#F6F6F4] p-5",
          className,
        )}
      >
        <svg
          viewBox="0 0 80 80"
          className="h-full w-full max-h-16 max-w-16 opacity-60"
          aria-hidden="true"
        >
          <path
            d="M22 30h36l-3.5 28h-29L22 30zm9-7a9 9 0 0 1 18 0"
            fill="none"
            stroke="#6B7280"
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
        "flex aspect-square items-center justify-center overflow-hidden rounded-2xl bg-[#F6F6F4] p-4",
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
