import {
  Apple,
  Baby,
  Beef,
  Croissant,
  CupSoda,
  HeartPulse,
  type LucideIcon,
  Milk,
  Package,
  PawPrint,
  ShoppingBag,
  Snowflake,
  SprayCan,
} from "lucide-react";

import type { DepartmentFacet } from "@/api/client";

export type CategoryStripProps = {
  departments: DepartmentFacet[];
  activeSlug?: string;
  onSelect: (slug: string | undefined) => void;
};

const DEPARTMENT_ICONS: Record<string, LucideIcon> = {
  abarrotes: ShoppingBag,
  "lacteos-y-huevos": Milk,
  bebidas: CupSoda,
  "frutas-y-verduras": Apple,
  "carnes-quesos-y-fiambres": Beef,
  limpieza: SprayCan,
  "higiene-salud-y-belleza": HeartPulse,
  mascotas: PawPrint,
  "panaderia-y-pasteleria": Croissant,
  congelados: Snowflake,
  "bebe-e-infantil": Baby,
  "mundo-bebe": Baby,
};

export function CategoryStrip({
  departments,
  activeSlug,
  onSelect,
}: CategoryStripProps) {
  if (departments.length === 0) {
    return null;
  }

  return (
    <nav aria-label="Categorías del catálogo">
      <div className="flex gap-2 overflow-x-auto pb-1">
        {departments.map((dept) => {
          const isActive = activeSlug === dept.slug;
          const Icon = DEPARTMENT_ICONS[dept.slug] ?? Package;

          return (
            <button
              key={dept.slug}
              type="button"
              aria-pressed={isActive}
              onClick={() => onSelect(isActive ? undefined : dept.slug)}
              className={`min-h-11 sm:min-h-10 shrink-0 inline-flex items-center gap-1.5 rounded-full border px-3.5 text-xs sm:text-sm font-medium transition-colors cursor-pointer ${
                isActive
                  ? "border-[#0F766E] bg-[#0F766E] text-white"
                  : "border-slate-200 bg-white text-[#0F172A] hover:border-slate-300 hover:bg-slate-50"
              }`}
            >
              <Icon
                className={`h-4 w-4 shrink-0 ${
                  isActive ? "text-white" : "text-[#0F766E]"
                }`}
                aria-hidden="true"
              />
              <span>{dept.label}</span>
              <span
                className={`text-xs tabular-nums ${
                  isActive ? "text-white/90" : "text-[#475569]"
                }`}
              >
                {dept.count}
              </span>
            </button>
          );
        })}
      </div>
    </nav>
  );
}
