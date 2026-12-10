import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate, useParams, useSearch } from "@tanstack/react-router";
import { ChevronRight } from "lucide-react";

import { fetchMeta, fetchSearch, type Retailer } from "@/api/client";
import { AdSlot } from "@/components/AdSlot";
import { ProductCard } from "@/components/ProductCard";
import { Button } from "@/components/ui/button";
import { ALL_RETAILERS, RETAILER_META } from "@/lib/format";
import { buildBreadcrumbJsonLd, getSiteOrigin, useDocumentMeta } from "@/lib/seo";
import { type CategorySearchParams, DEFAULT_HOME_SEARCH } from "@/router";
import { useBasketStore } from "@/store/basketStore";

export function CategoryPage() {
  const { slug } = useParams({ from: "/categoria/$slug" });
  const search = useSearch({ from: "/categoria/$slug" });
  const navigate = useNavigate({ from: "/categoria/$slug" });

  const currentPage = search.page ?? 1;
  const sort = search.sort ?? "relevance";
  const onlyComparable = search.only_comparable ?? false;
  const hasRealDrop = search.has_real_drop ?? false;

  const itemsInBasket = useBasketStore((s) => s.items);
  const addItem = useBasketStore((s) => s.addItem);
  const setQty = useBasketStore((s) => s.setQty);

  const metaQuery = useQuery({
    queryKey: ["meta"],
    queryFn: fetchMeta,
    staleTime: 5 * 60_000,
  });

  const department = metaQuery.data?.departments.find((d) => d.slug === slug);
  const isNotFound = Boolean(metaQuery.data && !department);

  useDocumentMeta({
    title: department
      ? `Precios de ${department.label} en supermercados del Perú`
      : isNotFound
        ? "Categoría no encontrada"
        : "Cargando categoría",
    description: department
      ? `Compara precios de ${department.label} en PlazaVea, Metro, Wong y Tottus. Revisa descuentos reales y agrega a tu lista.`
      : "Explora categorías de supermercados en Perú en CanastaPE.",
    canonicalPath: `/categoria/${encodeURIComponent(slug)}`,
    jsonLd: department
      ? buildBreadcrumbJsonLd(
          [
            { name: "Inicio", path: "/" },
            { name: department.label, path: `/categoria/${encodeURIComponent(slug)}` },
          ],
          getSiteOrigin(),
        )
      : null,
  });

  const searchQuery = useQuery({
    queryKey: [
      "category-search",
      slug,
      search.retailer,
      onlyComparable,
      hasRealDrop,
      sort,
      currentPage,
    ],
    queryFn: () =>
      fetchSearch({
        department: slug,
        retailer: search.retailer,
        only_comparable: onlyComparable,
        has_real_drop: hasRealDrop,
        sort,
        page: currentPage,
        page_size: 24,
      }),
    enabled: Boolean(department),
  });

  const updateSearch = (patch: Partial<CategorySearchParams>) => {
    void navigate({
      search: (prev: CategorySearchParams) => ({
        ...prev,
        ...patch,
        page: patch.page ?? 1,
      }),
    });
  };

  if (metaQuery.isLoading) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-[#475569]">
        Cargando categoría...
      </div>
    );
  }

  if (isNotFound || !department) {
    return (
      <div className="rounded-2xl border border-slate-200 bg-white p-8 text-center space-y-4">
        <h1 className="text-xl font-bold text-[#0F172A]">Categoría no encontrada</h1>
        <p className="text-sm text-[#475569]">
          No encontramos la categoría solicitada en el catálogo actual.
        </p>
        <Link
          to="/"
          search={DEFAULT_HOME_SEARCH}
          className="inline-flex min-h-11 items-center rounded-lg bg-[#0F766E] px-4 text-sm font-semibold text-white hover:bg-[#115E59]"
        >
          Volver al inicio
        </Link>
      </div>
    );
  }

  const items = searchQuery.data?.items ?? [];
  const totalCount = searchQuery.data?.total ?? department.count;

  return (
    <div className="space-y-6">
      <nav aria-label="Breadcrumb" className="flex items-center gap-1.5 text-xs text-[#475569]">
        <Link to="/" search={DEFAULT_HOME_SEARCH} className="hover:text-[#0F172A] hover:underline">
          Inicio
        </Link>
        <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
        <span className="font-semibold text-[#0F172A]">{department.label}</span>
      </nav>

      <header className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6">
        <h1 className="text-2xl font-bold tracking-tight text-[#0F172A] sm:text-3xl">
          Precios de {department.label} en supermercados del Perú
        </h1>
        <p className="mt-1.5 text-sm text-[#475569] tabular-nums">
          {totalCount.toLocaleString("es-PE")} productos comparados en PlazaVea, Metro, Wong y
          Tottus.
        </p>
      </header>

      <section
        aria-label="Filtros de categoría"
        className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-4"
      >
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => updateSearch({ retailer: undefined, page: 1 })}
            className={`min-h-9 rounded-lg border px-2.5 text-xs font-medium cursor-pointer ${
              !search.retailer
                ? "border-[#0F766E] bg-[#0F766E] text-white"
                : "border-slate-300 bg-white text-[#0F172A] hover:bg-slate-50"
            }`}
          >
            Todos
          </button>
          {ALL_RETAILERS.map((ret) => {
            const active = search.retailer === ret;
            return (
              <button
                key={ret}
                type="button"
                onClick={() =>
                  updateSearch({ retailer: active ? undefined : (ret as Retailer), page: 1 })
                }
                className={`min-h-9 rounded-lg border px-2.5 text-xs font-medium cursor-pointer ${
                  active
                    ? "border-[#0F766E] bg-[#0F766E] text-white"
                    : "border-slate-300 bg-white text-[#0F172A] hover:bg-slate-50"
                }`}
              >
                {RETAILER_META[ret].label}
              </button>
            );
          })}
          <label className="ml-1 flex cursor-pointer items-center gap-1.5 text-xs font-medium text-[#0F172A]">
            <input
              type="checkbox"
              checked={onlyComparable}
              onChange={(e) => updateSearch({ only_comparable: e.target.checked, page: 1 })}
              className="h-4 w-4 rounded border-slate-300 accent-[#0F766E]"
            />
            <span>2+ tiendas</span>
          </label>
          <label className="flex cursor-pointer items-center gap-1.5 text-xs font-medium text-[#0F172A]">
            <input
              type="checkbox"
              checked={hasRealDrop}
              onChange={(e) => updateSearch({ has_real_drop: e.target.checked, page: 1 })}
              className="h-4 w-4 rounded border-slate-300 accent-[#0F766E]"
            />
            <span>Bajadas reales</span>
          </label>
        </div>

        <div className="flex items-center gap-2">
          <label htmlFor="category-sort-select" className="text-xs font-medium text-[#475569]">
            Ordenar:
          </label>
          <select
            id="category-sort-select"
            value={sort}
            onChange={(e) =>
              updateSearch({ sort: e.target.value as CategorySearchParams["sort"], page: 1 })
            }
            className="min-h-9 rounded-lg border border-slate-300 bg-white px-2.5 text-sm text-[#0F172A]"
          >
            <option value="relevance">Relevancia</option>
            <option value="price_asc">Menor precio</option>
            <option value="spread_desc">Mayor diferencia</option>
            <option value="drop_desc">Mayor bajada 30d</option>
          </select>
        </div>
      </section>

      {searchQuery.isLoading ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-[#475569]">
          Cargando productos de {department.label}...
        </div>
      ) : searchQuery.isError ? (
        <div className="rounded-xl border border-red-200 bg-red-50 p-6 text-center text-sm text-[#B91C1C]">
          No pudimos cargar los productos de esta categoría.
        </div>
      ) : items.length === 0 ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-[#475569]">
          No hay productos que coincidan con los filtros seleccionados.
        </div>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-2.5 sm:gap-4 lg:grid-cols-3">
            {items.map((item) => (
              <ProductCard
                key={item.trade_item_id}
                item={item}
                qtyInList={itemsInBasket[item.trade_item_id]?.qty ?? 0}
                onAdd={addItem}
                onSetQty={setQty}
              />
            ))}
          </div>

          {searchQuery.data && searchQuery.data.total > 24 ? (
            <div className="flex items-center justify-center gap-2">
              <Button
                variant="secondary"
                size="sm"
                disabled={currentPage <= 1}
                onClick={() => updateSearch({ page: currentPage - 1 })}
              >
                Anterior
              </Button>
              <span className="text-sm text-[#475569] tabular-nums">
                Página {currentPage}
              </span>
              <Button
                variant="secondary"
                size="sm"
                disabled={currentPage * 24 >= searchQuery.data.total}
                onClick={() => updateSearch({ page: currentPage + 1 })}
              >
                Siguiente
              </Button>
            </div>
          ) : null}
        </>
      )}

      <section
        aria-label={`Preguntas frecuentes sobre ${department.label}`}
        className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6 space-y-3"
      >
        <h2 className="text-base font-bold text-[#0F172A]">
          Preguntas frecuentes sobre {department.label}
        </h2>
        <div className="divide-y divide-slate-100">
          <details className="py-2.5">
            <summary className="cursor-pointer text-sm font-semibold text-[#0F172A]">
              ¿Cómo detecta CanastaPE descuentos reales en {department.label}?
            </summary>
            <p className="mt-1.5 text-sm text-[#475569]">
              Comparamos el precio actual frente a la mediana observada en los últimos 30 días en la
              misma tienda, filtrando precios tachados inflados.
            </p>
          </details>
          <details className="py-2.5">
            <summary className="cursor-pointer text-sm font-semibold text-[#0F172A]">
              ¿Puedo comparar presentaciones de distinto tamaño en {department.label}?
            </summary>
            <p className="mt-1.5 text-sm text-[#475569]">
              Sí. En la ficha de cada producto calculamos el precio por unidad estándar (kg, litro o
              unidad) y mostramos equivalentes más baratos.
            </p>
          </details>
          <details className="py-2.5">
            <summary className="cursor-pointer text-sm font-semibold text-[#0F172A]">
              ¿Qué supermercados cubre la categoría {department.label}?
            </summary>
            <p className="mt-1.5 text-sm text-[#475569]">
              Cubrimos diariamente los catálogos públicos en línea de PlazaVea, Metro, Wong y
              Tottus en el Perú.
            </p>
          </details>
        </div>
      </section>

      {items.length > 0 && !searchQuery.isError ? (
        <AdSlot slotId="category-post-list" variant="post-list" />
      ) : null}
    </div>
  );
}
