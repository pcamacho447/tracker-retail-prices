import { Link } from "@tanstack/react-router";

import { formatDateShort } from "@/lib/format";
import { DEFAULT_HOME_SEARCH } from "@/router";

export function Footer({ dataDt }: { dataDt?: string }) {
  return (
    <footer className="mt-16 border-t border-[var(--hairline)]">
      <div className="mx-auto max-w-[1200px] px-4 py-10 sm:px-6">
        <div className="grid grid-cols-1 gap-8 md:grid-cols-3">
          <div className="space-y-2">
            <p className="text-sm font-semibold tracking-tight text-[var(--ink)]">CanastaPE</p>
            <p className="text-sm leading-relaxed text-[var(--ink-muted)]">
              Comparador independiente de precios en supermercados de Perú. No estamos afiliados ni
              patrocinados por PlazaVea, Metro, Wong ni Tottus.
            </p>
            {dataDt ? (
              <p className="text-xs text-[var(--ink-muted)] tabular-nums">
                Última actualización de datos: {formatDateShort(dataDt)}
              </p>
            ) : null}
          </div>

          <div className="space-y-2.5">
            <h2 className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-muted)]">
              Explorar
            </h2>
            <ul className="space-y-1.5 text-sm">
              <li>
                <Link
                  to="/"
                  search={DEFAULT_HOME_SEARCH}
                  className="text-[var(--ink-muted)] transition-colors hover:text-[var(--ink)]"
                >
                  Buscador
                </Link>
              </li>
              <li>
                <Link
                  to="/ofertas"
                  className="text-[var(--ink-muted)] transition-colors hover:text-[var(--ink)]"
                >
                  Ofertas
                </Link>
              </li>
              <li>
                <Link
                  to="/ranking"
                  className="text-[var(--ink-muted)] transition-colors hover:text-[var(--ink)]"
                >
                  Ranking diario
                </Link>
              </li>
              <li>
                <Link
                  to="/comparar/$pair"
                  params={{ pair: "plaza-vea-vs-tottus" }}
                  className="text-[var(--ink-muted)] transition-colors hover:text-[var(--ink)]"
                >
                  PlazaVea vs Tottus
                </Link>
              </li>
              <li>
                <Link
                  to="/comparar/$pair"
                  params={{ pair: "metro-vs-tottus" }}
                  className="text-[var(--ink-muted)] transition-colors hover:text-[var(--ink)]"
                >
                  Metro vs Tottus
                </Link>
              </li>
              <li>
                <Link
                  to="/comparar/$pair"
                  params={{ pair: "wong-vs-tottus" }}
                  className="text-[var(--ink-muted)] transition-colors hover:text-[var(--ink)]"
                >
                  Wong vs Tottus
                </Link>
              </li>
              <li>
                <Link
                  to="/lista"
                  aria-label="Ir al optimizador de canasta"
                  className="text-[var(--ink-muted)] transition-colors hover:text-[var(--ink)]"
                >
                  Mi Lista
                </Link>
              </li>
            </ul>
          </div>

          <div className="space-y-2.5">
            <h2 className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-muted)]">
              Transparencia
            </h2>
            <ul className="space-y-1.5 text-sm">
              <li>
                <Link
                  to="/metodologia"
                  className="text-[var(--ink-muted)] transition-colors hover:text-[var(--ink)]"
                >
                  Metodología
                </Link>
              </li>
              <li>
                <Link
                  to="/privacidad"
                  className="text-[var(--ink-muted)] transition-colors hover:text-[var(--ink)]"
                >
                  Privacidad
                </Link>
              </li>
              <li>
                <Link
                  to="/terminos"
                  className="text-[var(--ink-muted)] transition-colors hover:text-[var(--ink)]"
                >
                  Términos de uso
                </Link>
              </li>
              <li>
                <Link
                  to="/contacto"
                  className="text-[var(--ink-muted)] transition-colors hover:text-[var(--ink)]"
                >
                  Contacto
                </Link>
              </li>
            </ul>
          </div>
        </div>
      </div>
    </footer>
  );
}
