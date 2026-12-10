import { Dialog } from "@base-ui/react/dialog";
import { Link } from "@tanstack/react-router";
import { Heart, Plus, Trash2, X } from "lucide-react";
import { useMemo } from "react";

import { ProductImage } from "@/components/ProductImage";
import { Button } from "@/components/ui/button";
import { useBasketStore } from "@/store/basketStore";
import { useFavoritesStore } from "@/store/favoritesStore";

type FavoritesDrawerProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
};

export function FavoritesDrawer({ open, onOpenChange }: FavoritesDrawerProps) {
  const itemsMap = useFavoritesStore((s) => s.items);
  const removeFavorite = useFavoritesStore((s) => s.removeFavorite);
  const addItem = useBasketStore((s) => s.addItem);

  const favorites = useMemo(
    () =>
      Object.values(itemsMap).sort((a, b) =>
        b.savedAt.localeCompare(a.savedAt),
      ),
    [itemsMap],
  );

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Backdrop className="fixed inset-0 z-40 bg-black/25" />
        <Dialog.Popup className="fixed inset-y-0 right-0 z-50 flex w-full max-w-sm flex-col border-l border-[var(--hairline)] bg-[var(--canvas)]">
          <div className="flex items-center justify-between border-b border-[var(--hairline)] px-4 py-3">
            <Dialog.Title className="text-base font-semibold text-[var(--ink)]">
              Mis Favoritos
            </Dialog.Title>
            <Dialog.Close
              aria-label="Cerrar favoritos"
              className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-md text-[var(--ink-muted)] hover:bg-[var(--surface-subtle)] hover:text-[var(--ink)] cursor-pointer"
            >
              <X className="h-5 w-5" aria-hidden="true" />
            </Dialog.Close>
          </div>

          <div className="flex-1 overflow-y-auto p-4">
            {favorites.length === 0 ? (
              <div className="flex h-full flex-col items-center justify-center px-4 py-12 text-center">
                <span className="mb-3 inline-flex h-12 w-12 items-center justify-center rounded-full bg-[var(--surface-subtle)] text-[var(--ink-muted)]">
                  <Heart className="h-6 w-6" aria-hidden="true" />
                </span>
                <p className="text-sm font-semibold text-[var(--ink)]">
                  Aún no tienes favoritos
                </p>
                <p className="mt-1.5 text-xs leading-relaxed text-[var(--ink-muted)]">
                  Toca el corazón en cualquier producto para guardarlo aquí y seguir
                  su precio semanalmente sin registrarte.
                </p>
              </div>
            ) : (
              <ul className="divide-y divide-[var(--hairline)]">
                {favorites.map((fav) => (
                  <li
                    key={fav.tradeItemId}
                    className="flex items-start gap-3 py-3.5"
                  >
                    <ProductImage
                      src={fav.imageThumbUrl}
                      departmentSlug={fav.departmentSlug}
                      alt={fav.name}
                      className="h-12 w-12 shrink-0 p-1.5"
                    />
                    <div className="min-w-0 flex-1">
                      <Link
                        to="/producto/$tradeItemId"
                        params={{ tradeItemId: fav.tradeItemId }}
                        onClick={() => onOpenChange(false)}
                        className="line-clamp-2 text-sm font-semibold text-[var(--ink)] hover:underline"
                      >
                        {fav.name}
                      </Link>
                      <div className="mt-2 flex flex-wrap items-center gap-2">
                        <Button
                          size="sm"
                          variant="primary"
                          className="min-h-10 px-2.5 text-xs"
                          onClick={() => addItem(fav.tradeItemId, 1, fav.name)}
                        >
                          <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>+ Lista</span>
                        </Button>
                        <Button
                          size="sm"
                          variant="ghost"
                          className="min-h-10 px-2.5 text-xs text-[var(--ink-muted)]"
                          onClick={() => removeFavorite(fav.tradeItemId)}
                        >
                          <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>Quitar</span>
                        </Button>
                      </div>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
