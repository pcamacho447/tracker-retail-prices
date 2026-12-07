import { useMemo, useState } from "react";

import { cn } from "@/lib/utils";

type ProductImageProps = {
  src?: string | null;
  fallbackUrls?: string[];
  departmentSlug?: string;
  alt: string;
  className?: string;
};

const DEPT_ICON_COLORS: Record<string, { bg: string; fg: string; label: string }> = {
  abarrotes: { bg: "#FEF3C7", fg: "#B45309", label: "Abarrotes" },
  "lacteos-y-huevos": { bg: "#DBEAFE", fg: "#1D4ED8", label: "Lácteos" },
  bebidas: { bg: "#E0F2FE", fg: "#0369A1", label: "Bebidas" },
  "frutas-y-verduras": { bg: "#DCFCE7", fg: "#15803D", label: "Frescos" },
  "carnes-quesos-y-fiambres": { bg: "#FEE2E2", fg: "#B91C1C", label: "Carnes" },
  limpieza: { bg: "#CCFBF1", fg: "#0F766E", label: "Limpieza" },
  mascotas: { bg: "#F3E8FF", fg: "#7E22CE", label: "Mascotas" },
  "panaderia-y-pasteleria": { bg: "#FFEDD5", fg: "#C2410C", label: "Panadería" },
  "higiene-salud-y-belleza": { bg: "#FCE7F3", fg: "#BE185D", label: "Higiene" },
};

export function ProductImage({
  src,
  fallbackUrls = [],
  departmentSlug = "otros",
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
  const palette = DEPT_ICON_COLORS[departmentSlug] ?? {
    bg: "#F1F5F9",
    fg: "#475569",
    label: "Producto",
  };

  if (!currentUrl) {
    return (
      <div
        role="img"
        aria-label={alt}
        className={cn(
          "flex aspect-square items-center justify-center rounded-lg bg-white p-3",
          className,
        )}
      >
        <svg
          viewBox="0 0 80 80"
          className="h-full w-full max-h-20 max-w-20"
          aria-hidden="true"
        >
          <rect x="6" y="6" width="68" height="68" rx="14" fill={palette.bg} />
          <path
            d="M24 32h32l-3 24H27L24 32zm8-6a8 8 0 0 1 16 0"
            fill="none"
            stroke={palette.fg}
            strokeWidth="3.5"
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
        "flex aspect-square items-center justify-center overflow-hidden rounded-lg bg-white",
        className,
      )}
    >
      <img
        src={currentUrl}
        alt={alt}
        referrerPolicy="no-referrer"
        loading="lazy"
        onError={() => setIndex((prev) => prev + 1)}
        className="h-full w-full object-contain p-1"
      />
    </div>
  );
}
