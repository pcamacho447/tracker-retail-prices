import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate, useParams, useSearch } from "@tanstack/react-router";
import { ChevronRight } from "lucide-react";
import { useState } from "react";

import { fetchMeta, fetchSearch } from "@/api/client";
import { AdSlot } from "@/components/AdSlot";
import { CategoryStrip } from "@/components/CategoryStrip";
import { CatalogFilterButton, PantryStrip, usePantryCatalog } from "@/components/PantryStrip";
import { CatalogLayoutToggle, ProductCard, type CatalogLayout } from "@/components/ProductCard";
import { Button } from "@/components/ui/button";
import { ALL_RETAILERS, RETAILER_META } from "@/lib/format";
import { buildBreadcrumbJsonLd, getSiteOrigin, useDocumentMeta } from "@/lib/seo";
import { type CategorySearchParams, DEFAULT_HOME_SEARCH } from "@/router";
import { useBasketStore } from "@/store/basketStore";

const PAGE_SIZE = 24;

export function CategoryPage() {
  const { slug } = useParams({ from: "/categoria/$slug" });
  const search = useSearch({ from: "/categoria/$slug" });
  const navigate = useNavigate({ from: "/categoria/$slug" });
  const [layout, setLayout] = useState<CatalogLayout>("grid");
  const [showPantry, setShowPantry] = useState(false);

  const currentPage = search.page ?? 1;
  const sort = search.sort ?? "relevance";
  const onlyComparable = search.only_comparable ?? false;
  const hasRealDrop = search.has_real_drop ?? false;
  const hasCard = search.has_card ?? false;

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
  const pantry = usePantryCatalog(showPantry && Boolean(department), { ...search, department: slug });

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
      hasCard,
      sort,
      currentPage,
    ],
    queryFn: () =>
      fetchSearch({
        department: slug,
        retailer: search.retailer,
        only_comparable: onlyComparable,
        has_real_drop: hasRealDrop,
        has_card: hasCard,
        sort,
        page: currentPage,
        page_size: PAGE_SIZE,
      }),
    enabled: Boolean(department) && !showPantry,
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
      <div className="py-12 text-center text-sm text-[var(--ink-muted)]">
        Cargando categoría...
      </div>
    );
  }

  if (isNotFound || !department) {
    return (
      <div className="py-12 text-center space-y-4">
        <h1 className="text-xl font-semibold text-[var(--ink)]">Categoría no encontrada</h1>
        <p className="text-sm text-[var(--ink-muted)]">
          No encontramos la categoría solicitada en el catálogo actual.
        </p>
        <Link
          to="/"
          search={DEFAULT_HOME_SEARCH}
          className="inline-flex min-h-10 items-center rounded-md bg-[var(--ink)] px-4 text-sm font-medium text-[var(--canvas)] hover:opacity-90"
        >
          Volver al inicio
        </Link>
      </div>
    );
  }

  const items = showPantry
    ? pantry.items.slice((currentPage - 1) * PAGE_SIZE, currentPage * PAGE_SIZE)
    : searchQuery.data?.items ?? [];
  const totalCount = showPantry ? pantry.items.length : searchQuery.data?.total ?? department.count;
  const catalogPending = showPantry ? pantry.loading : searchQuery.isLoading;

  return (
    <div className="space-y-8 sm:space-y-10">
      <nav aria-label="Breadcrumb" className="flex items-center gap-1.5 text-xs text-[var(--ink-muted)]">
        <Link to="/" search={DEFAULT_HOME_SEARCH} className="hover:text-[var(--ink)] hover:underline underline-offset-4">
          Inicio
        </Link>
        <ChevronRight className="h-3.5 w-3.5 text-[var(--ink-faint)]" aria-hidden="true" />
        <span className="font-medium text-[var(--ink)]">{department.label}</span>
      </nav>

      <header className="space-y-3 border-b border-[var(--hairline)] pb-8">
        <h1 className="max-w-3xl text-3xl font-extrabold leading-[1.05] text-[var(--ink)] sm:text-5xl">
          Precios de {department.label} en supermercados del Perú
        </h1>
        <p className="font-mono-num text-xs uppercase tracking-wide text-[var(--ink-muted)]">
          {totalCount.toLocaleString("es-PE")} productos comparados en PlazaVea, Metro, Wong y
          Tottus.
        </p>
      </header>

      <CategoryStrip
        departments={metaQuery.data?.departments ?? []}
        activeSlug={slug}
        onSelect={(departmentSlug) => {
          if (departmentSlug) {
            void navigate({ to: "/categoria/$slug", params: { slug: departmentSlug }, search: { ...search, page: 1 } });
          } else {
            void navigate({ to: "/", search: DEFAULT_HOME_SEARCH });
          }
        }}
      />

      <section
        aria-label="Filtros de categoría"
        className="flex flex-wrap items-center justify-between gap-3 border-y border-[var(--hairline)] py-3"
      >
        <div className="flex flex-wrap items-center gap-1.5">
          <CatalogFilterButton pressed={!search.retailer} onClick={() => updateSearch({ retailer: undefined })}>
            Todas
          </CatalogFilterButton>
          {ALL_RETAILERS.map((ret) => {
            const active = search.retailer === ret;
            return (
              <CatalogFilterButton
                key={ret}
                pressed={active}
                onClick={() =>
                  updateSearch({ retailer: active ? undefined : ret })
                }
              >
                <span className={`size-1.5 rounded-full ${RETAILER_META[ret].dotClass}`} aria-hidden="true" />
                {RETAILER_META[ret].label}
              </CatalogFilterButton>
            );
          })}
          <CatalogFilterButton pressed={onlyComparable} onClick={() => updateSearch({ only_comparable: !onlyComparable })}>
            2+ tiendas
          </CatalogFilterButton>
          <CatalogFilterButton pressed={hasRealDrop} onClick={() => updateSearch({ has_real_drop: !hasRealDrop })}>
            Bajadas reales
          </CatalogFilterButton>
          <CatalogFilterButton pressed={hasCard} onClick={() => updateSearch({ has_card: !hasCard })}>
            Con precio tarjeta
          </CatalogFilterButton>
          <CatalogFilterButton pressed={showPantry} onClick={() => {
            setShowPantry(!showPantry);
            updateSearch({ page: 1 });
          }}>
            Mi Despensa ({pantry.count})
          </CatalogFilterButton>
        </div>

        <div className="flex items-center gap-2">
          <label htmlFor="category-sort-select" className="text-xs font-medium text-[var(--ink-muted)]">
            Ordenar:
          </label>
          <select
            id="category-sort-select"
            value={sort}
            onChange={(e) =>
              updateSearch({ sort: e.target.value as CategorySearchParams["sort"], page: 1 })
            }
            className="min-h-9 rounded-md border border-[var(--hairline-strong)] bg-transparent px-2.5 text-sm text-[var(--ink)] focus:border-[var(--ink)] focus:outline-none"
          >
            <option value="relevance">Relevancia</option>
            <option value="price_asc">Menor precio</option>
            <option value="spread_desc">Mayor diferencia</option>
            <option value="drop_desc">Mayor bajada 30d</option>
          </select>
          <CatalogLayoutToggle layout={layout} onChange={setLayout} />
        </div>
      </section>

      {showPantry ? <PantryStrip {...pantry} /> : null}

      {catalogPending ? (
        <div className="py-10 text-center text-sm text-[var(--ink-muted)]">
          Cargando productos de {department.label}...
        </div>
      ) : !showPantry && searchQuery.isError ? (
        <div className="py-10 text-center text-sm text-[var(--bad)]">
          No pudimos cargar los productos de esta categoría.
        </div>
      ) : items.length === 0 ? (
        <div className="py-10 text-center text-sm text-[var(--ink-muted)]">
          No hay productos que coincidan con los filtros seleccionados.
        </div>
      ) : (
        <>
          <div className={layout === "grid"
            ? "grid grid-cols-2 gap-x-4 gap-y-8 md:grid-cols-3 lg:grid-cols-4 lg:gap-x-6 lg:gap-y-10"
            : "divide-y divide-[var(--hairline)] border-y border-[var(--hairline)]"
          }>
            {items.map((item) => (
              <ProductCard
                key={item.trade_item_id}
                item={item}
                layout={layout}
                qtyInList={itemsInBasket[item.trade_item_id]?.qty ?? 0}
                onAdd={addItem}
                onSetQty={setQty}
              />
            ))}
          </div>

          {totalCount > PAGE_SIZE ? (
            <div className="flex items-center justify-center gap-3 pt-4">
              <Button
                variant="secondary"
                size="sm"
                disabled={currentPage <= 1}
                onClick={() => updateSearch({ page: currentPage - 1 })}
              >
                Anterior
              </Button>
              <span className="text-sm text-[var(--ink-muted)] price-num tabular-nums">
                Página {currentPage}
              </span>
              <Button
                variant="secondary"
                size="sm"
                disabled={currentPage * PAGE_SIZE >= totalCount}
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
        className="border-t border-[var(--hairline)] pt-10 space-y-4"
      >
        <h2 className="text-base font-semibold text-[var(--ink)]">
          Preguntas frecuentes sobre {department.label}
        </h2>
        <div className="divide-y divide-[var(--hairline)]">
          <details className="py-3">
            <summary className="cursor-pointer text-sm font-medium text-[var(--ink)]">
              ¿Cómo detecta CanastaPE descuentos reales en {department.label}?
            </summary>
            <p className="mt-2 text-sm text-[var(--ink-muted)]">
              Comparamos el precio actual frente a la mediana observada en los últimos 30 días en la
              misma tienda, filtrando precios tachados inflados.
            </p>
          </details>
          <details className="py-3">
            <summary className="cursor-pointer text-sm font-medium text-[var(--ink)]">
              ¿Puedo comparar presentaciones de distinto tamaño en {department.label}?
            </summary>
            <p className="mt-2 text-sm text-[var(--ink-muted)]">
              Sí. En la ficha de cada producto calculamos el precio por unidad estándar (kg, litro o
              unidad) y mostramos equivalentes más baratos.
            </p>
          </details>
          <details className="py-3">
            <summary className="cursor-pointer text-sm font-medium text-[var(--ink)]">
              ¿Qué supermercados cubre la categoría {department.label}?
            </summary>
            <p className="mt-2 text-sm text-[var(--ink-muted)]">
              Cubrimos diariamente los catálogos públicos en línea de PlazaVea, Metro, Wong y
              Tottus en el Perú.
            </p>
          </details>
        </div>
      </section>

      {!showPantry && items.length > 0 && !searchQuery.isError ? (
        <AdSlot slotId="category-post-list" variant="post-list" />
      ) : null}
    </div>
  );
}
