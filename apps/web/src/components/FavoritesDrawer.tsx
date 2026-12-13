import { Dialog } from "@base-ui/react/dialog";
import { Link } from "@tanstack/react-router";
import { Trash2, X } from "lucide-react";
import { useMemo, useState } from "react";

import { ProductImage } from "@/components/ProductImage";
import { Button } from "@/components/ui/button";
import { useBasketStore } from "@/store/basketStore";
import { useFavoritesStore } from "@/store/favoritesStore";
import { usePantryStore } from "@/store/pantryStore";

type FavoritesDrawerProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
};

export function FavoritesDrawer({ open, onOpenChange }: FavoritesDrawerProps) {
  const itemsMap = useFavoritesStore((s) => s.items);
  const removeFavorite = useFavoritesStore((s) => s.removeFavorite);
  const addToBasket = useBasketStore((s) => s.addItem);
  const addToPantry = usePantryStore((s) => s.addItem);
  const [feedback, setFeedback] = useState("");

  const favorites = useMemo(
    () =>
      Object.values(itemsMap).sort((a, b) =>
        b.savedAt.localeCompare(a.savedAt),
      ),
    [itemsMap],
  );

  return (
    <Dialog.Root open={open} onOpenChange={(nextOpen) => {
      if (!nextOpen) setFeedback("");
      onOpenChange(nextOpen);
    }}>
      <Dialog.Portal>
        <Dialog.Backdrop className="fixed inset-0 z-40 bg-black/40 transition-opacity duration-200 data-starting-style:opacity-0 data-ending-style:opacity-0" />
        <Dialog.Popup className="fixed inset-y-0 right-0 z-50 flex w-full max-w-sm flex-col border-l border-hairline bg-canvas text-ink transition-transform duration-200 data-starting-style:translate-x-full data-ending-style:translate-x-full">
          <header className="flex h-16 shrink-0 items-center justify-between border-b border-hairline px-5">
            <Dialog.Title className="font-display text-lg font-bold">
              Mis Favoritos
            </Dialog.Title>
            <Dialog.Close
              aria-label="Cerrar favoritos"
              className="grid size-11 cursor-pointer place-items-center text-muted hover:text-ink"
            >
              <X className="size-5" aria-hidden="true" />
            </Dialog.Close>
          </header>

          <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-5 py-4">
            <p role="status" className="sr-only">{feedback}</p>
            {favorites.length === 0 ? (
              <p className="py-9 text-center text-sm text-muted">Aún no tienes favoritos. Toca el corazón en un producto para guardarlo aquí.</p>
            ) : (
              <ul className="divide-y divide-hairline">
                {favorites.map((fav) => (
                  <li
                    key={fav.tradeItemId}
                    className="flex items-start gap-3 py-3.5"
                  >
                    <span aria-hidden="true" className="shrink-0">
                      <ProductImage src={fav.imageThumbUrl} departmentSlug={fav.departmentSlug} alt="" className="size-12 p-1.5" />
                    </span>
                    <div className="min-w-0 flex-1">
                      <Link
                        to="/producto/$tradeItemId"
                        params={{ tradeItemId: fav.tradeItemId }}
                        onClick={() => {
                          setFeedback("");
                          onOpenChange(false);
                        }}
                        className="block break-words text-sm font-semibold hover:underline"
                      >
                        {fav.name}
                      </Link>
                      <div className="mt-2 flex flex-wrap items-center gap-2">
                        <Button
                          size="sm"
                          className="min-h-10 px-2.5 text-xs"
                          onClick={() => {
                            addToBasket(fav.tradeItemId, 1, fav.name);
                            setFeedback(`${fav.name} en tu lista · ${useBasketStore.getState().items[fav.tradeItemId].qty}`);
                          }}
                        >
                          + Lista
                        </Button>
                        <Button
                          size="sm"
                          variant="secondary"
                          className="min-h-10 px-2.5 text-xs"
                          onClick={() => {
                            addToPantry({ tradeItemId: fav.tradeItemId, name: fav.name });
                            setFeedback(`${fav.name} en tu despensa`);
                          }}
                        >
                          + Despensa
                        </Button>
                        <Button
                          size="icon"
                          variant="ghost"
                          aria-label={`Quitar ${fav.name} de favoritos`}
                          onClick={() => removeFavorite(fav.tradeItemId)}
                        >
                          <Trash2 className="size-4" aria-hidden="true" />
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
