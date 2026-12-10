import { Link } from "@tanstack/react-router";

import { formatDateShort } from "@/lib/format";
import { DEFAULT_HOME_SEARCH } from "@/router";

export function Footer({ dataDt }: { dataDt?: string }) {
  return (
    <footer className="mt-12 border-t border-slate-200 bg-white">
      <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6">
        <div className="grid grid-cols-1 gap-8 md:grid-cols-3">
          <div className="space-y-2">
            <p className="text-base font-bold tracking-tight text-[#0F172A]">CanastaPE</p>
            <p className="text-sm leading-relaxed text-[#475569]">
              Comparador independiente de precios en supermercados de Perú. No estamos afiliados ni
              patrocinados por PlazaVea, Metro, Wong ni Tottus.
            </p>
            {dataDt ? (
              <p className="text-xs font-medium text-[#475569]">
                Última actualización de datos: {formatDateShort(dataDt)}
              </p>
            ) : null}
          </div>

          <div className="space-y-2">
            <h2 className="text-sm font-semibold text-[#0F172A]">Explorar</h2>
            <ul className="space-y-1.5 text-sm">
              <li>
                <Link
                  to="/"
                  search={DEFAULT_HOME_SEARCH}
                  className="text-[#475569] transition-colors hover:text-[#0F172A]"
                >
                  Buscador
                </Link>
              </li>
              <li>
                <Link
                  to="/ofertas"
                  className="text-[#475569] transition-colors hover:text-[#0F172A]"
                >
                  Ofertas
                </Link>
              </li>
              <li>
                <Link
                  to="/ranking"
                  className="text-[#475569] transition-colors hover:text-[#0F172A]"
                >
                  Ranking diario
                </Link>
              </li>
              <li>
                <Link
                  to="/comparar/$pair"
                  params={{ pair: "plaza-vea-vs-tottus" }}
                  className="text-[#475569] transition-colors hover:text-[#0F172A]"
                >
                  PlazaVea vs Tottus
                </Link>
              </li>
              <li>
                <Link
                  to="/comparar/$pair"
                  params={{ pair: "metro-vs-tottus" }}
                  className="text-[#475569] transition-colors hover:text-[#0F172A]"
                >
                  Metro vs Tottus
                </Link>
              </li>
              <li>
                <Link
                  to="/comparar/$pair"
                  params={{ pair: "wong-vs-tottus" }}
                  className="text-[#475569] transition-colors hover:text-[#0F172A]"
                >
                  Wong vs Tottus
                </Link>
              </li>
              <li>
                <Link
                  to="/lista"
                  aria-label="Ir al optimizador de canasta"
                  className="text-[#475569] transition-colors hover:text-[#0F172A]"
                >
                  Mi Lista
                </Link>
              </li>
            </ul>
          </div>

          <div className="space-y-2">
            <h2 className="text-sm font-semibold text-[#0F172A]">Transparencia</h2>
            <ul className="space-y-1.5 text-sm">
              <li>
                <Link
                  to="/metodologia"
                  className="text-[#475569] transition-colors hover:text-[#0F172A]"
                >
                  Metodología
                </Link>
              </li>
              <li>
                <Link
                  to="/privacidad"
                  className="text-[#475569] transition-colors hover:text-[#0F172A]"
                >
                  Privacidad
                </Link>
              </li>
              <li>
                <Link
                  to="/terminos"
                  className="text-[#475569] transition-colors hover:text-[#0F172A]"
                >
                  Términos de uso
                </Link>
              </li>
              <li>
                <Link
                  to="/contacto"
                  className="text-[#475569] transition-colors hover:text-[#0F172A]"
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
