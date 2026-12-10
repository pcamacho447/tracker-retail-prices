import { Link } from "@tanstack/react-router";

import { formatDateShort } from "@/lib/format";
import { DEFAULT_HOME_SEARCH } from "@/router";

export function Footer({ dataDt }: { dataDt?: string }) {
  return (
    <footer className="mt-16 border-t border-neutral-200/70 bg-white">
      <div className="mx-auto max-w-7xl px-4 py-10 sm:px-6">
        <div className="grid grid-cols-1 gap-8 md:grid-cols-3">
          <div className="space-y-2">
            <p className="text-base font-semibold tracking-tight text-[#111827]">CanastaPE</p>
            <p className="text-sm leading-relaxed text-[#6B7280]">
              Comparador independiente de precios en supermercados de Perú. No estamos afiliados ni
              patrocinados por PlazaVea, Metro, Wong ni Tottus.
            </p>
            {dataDt ? (
              <p className="text-xs font-medium text-[#6B7280]">
                Última actualización de datos: {formatDateShort(dataDt)}
              </p>
            ) : null}
          </div>

          <div className="space-y-2">
            <h2 className="text-sm font-semibold text-[#111827]">Explorar</h2>
            <ul className="space-y-1.5 text-sm">
              <li>
                <Link
                  to="/"
                  search={DEFAULT_HOME_SEARCH}
                  className="text-[#6B7280] transition-colors hover:text-[#111827]"
                >
                  Buscador
                </Link>
              </li>
              <li>
                <Link
                  to="/ofertas"
                  className="text-[#6B7280] transition-colors hover:text-[#111827]"
                >
                  Ofertas
                </Link>
              </li>
              <li>
                <Link
                  to="/ranking"
                  className="text-[#6B7280] transition-colors hover:text-[#111827]"
                >
                  Ranking diario
                </Link>
              </li>
              <li>
                <Link
                  to="/comparar/$pair"
                  params={{ pair: "plaza-vea-vs-tottus" }}
                  className="text-[#6B7280] transition-colors hover:text-[#111827]"
                >
                  PlazaVea vs Tottus
                </Link>
              </li>
              <li>
                <Link
                  to="/comparar/$pair"
                  params={{ pair: "metro-vs-tottus" }}
                  className="text-[#6B7280] transition-colors hover:text-[#111827]"
                >
                  Metro vs Tottus
                </Link>
              </li>
              <li>
                <Link
                  to="/comparar/$pair"
                  params={{ pair: "wong-vs-tottus" }}
                  className="text-[#6B7280] transition-colors hover:text-[#111827]"
                >
                  Wong vs Tottus
                </Link>
              </li>
              <li>
                <Link
                  to="/lista"
                  aria-label="Ir al optimizador de canasta"
                  className="text-[#6B7280] transition-colors hover:text-[#111827]"
                >
                  Mi Lista
                </Link>
              </li>
            </ul>
          </div>

          <div className="space-y-2">
            <h2 className="text-sm font-semibold text-[#111827]">Transparencia</h2>
            <ul className="space-y-1.5 text-sm">
              <li>
                <Link
                  to="/metodologia"
                  className="text-[#6B7280] transition-colors hover:text-[#111827]"
                >
                  Metodología
                </Link>
              </li>
              <li>
                <Link
                  to="/privacidad"
                  className="text-[#6B7280] transition-colors hover:text-[#111827]"
                >
                  Privacidad
                </Link>
              </li>
              <li>
                <Link
                  to="/terminos"
                  className="text-[#6B7280] transition-colors hover:text-[#111827]"
                >
                  Términos de uso
                </Link>
              </li>
              <li>
                <Link
                  to="/contacto"
                  className="text-[#6B7280] transition-colors hover:text-[#111827]"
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
