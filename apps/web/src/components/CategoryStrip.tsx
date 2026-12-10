import type { DepartmentFacet } from "@/api/client";
import { cn } from "@/lib/utils";

export type CategoryStripProps = {
  departments: DepartmentFacet[];
  activeSlug?: string;
  onSelect: (slug: string | undefined) => void;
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
      <div className="flex gap-5 overflow-x-auto border-b border-[var(--hairline)]">
        {departments.map((dept) => {
          const isActive = activeSlug === dept.slug;

          return (
            <button
              key={dept.slug}
              type="button"
              aria-pressed={isActive}
              onClick={() => onSelect(isActive ? undefined : dept.slug)}
              className={cn(
                "-mb-px inline-flex min-h-10 shrink-0 items-baseline gap-1.5 border-b-2 pb-2.5 pt-1 text-sm transition-colors cursor-pointer",
                isActive
                  ? "border-[var(--ink)] font-semibold text-[var(--ink)]"
                  : "border-transparent text-[var(--ink-muted)] hover:text-[var(--ink)]",
              )}
            >
              <span>{dept.label}</span>
              <span className="price-num text-xs text-[var(--ink-muted)] tabular-nums">
                {dept.count}
              </span>
            </button>
          );
        })}
      </div>
    </nav>
  );
}
