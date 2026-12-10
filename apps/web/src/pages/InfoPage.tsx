import { Link } from "@tanstack/react-router";
import { Lock, Mail, Scale, ShieldCheck } from "lucide-react";

import { DEFAULT_HOME_SEARCH } from "@/router";
import { buildBreadcrumbJsonLd, getSiteOrigin, useDocumentMeta } from "@/lib/seo";

export type InfoSection = "metodologia" | "privacidad" | "terminos" | "contacto";

const SECTION_META: Record<InfoSection, { title: string; description: string }> = {
  metodologia: {
    title: "Metodología de comparación y auditoría",
    description:
      "Cómo recopilamos, auditamos con la mediana de 30 días y optimizamos tu canasta en PlazaVea, Metro, Wong y Tottus.",
  },
  privacidad: {
    title: "Política de Privacidad",
    description:
      "Política de privacidad de CanastaPE: sin registro, almacenamiento local y cumplimiento de la Ley N.° 29733.",
  },
  terminos: {
    title: "Términos de Uso",
    description:
      "Condiciones de uso y carácter referencial de precios e independencia de CanastaPE.",
  },
  contacto: {
    title: "Contacto",
    description:
      "Reporta precios desactualizados o contáctanos directamente en CanastaPE.",
  },
};

const NAV_ITEMS: Array<{
  id: InfoSection;
  to: "/metodologia" | "/privacidad" | "/terminos" | "/contacto";
  label: string;
}> = [
  { id: "metodologia", to: "/metodologia", label: "Metodología" },
  { id: "privacidad", to: "/privacidad", label: "Privacidad" },
  { id: "terminos", to: "/terminos", label: "Términos de uso" },
  { id: "contacto", to: "/contacto", label: "Contacto" },
];

export function InfoPage({ section }: { section: InfoSection }) {
  const meta = SECTION_META[section];
  useDocumentMeta({
    title: meta.title,
    description: meta.description,
    canonicalPath: `/${section}`,
    jsonLd: buildBreadcrumbJsonLd(
      [
        { name: "Inicio", path: "/" },
        { name: meta.title, path: `/${section}` },
      ],
      getSiteOrigin(),
    ),
  });

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <nav
        aria-label="Secciones informativas"
        className="flex flex-wrap gap-2 rounded-xl border border-slate-200 bg-white p-2"
      >
        {NAV_ITEMS.map((item) => {
          const active = item.id === section;
          return (
            <Link
              key={item.id}
              to={item.to}
              aria-current={active ? "page" : undefined}
              className={`inline-flex min-h-11 items-center rounded-lg px-3.5 text-sm font-medium transition-colors ${
                active
                  ? "bg-[#0F766E] text-white"
                  : "text-[#0F172A] hover:bg-slate-100"
              }`}
            >
              {item.label}
            </Link>
          );
        })}
      </nav>

      <article className="rounded-2xl border border-slate-200 bg-white p-6 sm:p-8 space-y-6">
        {section === "metodologia" ? (
          <>
            <header className="space-y-2">
              <div className="inline-flex items-center gap-2 rounded-full bg-[#F0FDFA] px-3 py-1 text-xs font-semibold text-[#0F766E]">
                <ShieldCheck className="h-4 w-4" aria-hidden="true" />
                <span>Transparencia de precios</span>
              </div>
              <h1 className="text-2xl font-bold tracking-tight text-[#0F172A]">
                Metodología de comparación y auditoría
              </h1>
              <p className="text-sm text-[#475569]">
                Cómo recopilamos, auditamos y calculamos el ahorro real en supermercados del Perú.
              </p>
            </header>

            <section className="space-y-2 text-sm leading-relaxed text-[#0F172A]">
              <h2 className="text-base font-bold text-[#0F172A]">
                1. Cobertura diaria en 4 supermercados
              </h2>
              <p className="text-[#475569]">
                CanastaPE analiza diariamente los precios públicos publicados en línea por PlazaVea,
                Metro, Wong y Tottus, agrupando productos equivalentes por código GTIN y atributos
                estandarizados (marca, presentación y unidad de medida).
              </p>
            </section>

            <section className="space-y-2 text-sm leading-relaxed text-[#0F172A]">
              <h2 className="text-base font-bold text-[#0F172A]">
                2. Mediana de 30 días y detección de ofertas infladas
              </h2>
              <p className="text-[#475569]">
                Un precio tachado no siempre representa un descuento real. Para evitar ofertas
                infladas, comparamos el precio de venta actual contra la{" "}
                <strong className="font-semibold text-[#0F172A]">mediana de los últimos 30 días</strong>{" "}
                observados en esa misma tienda. Solo marcamos una rebaja como{" "}
                <strong className="font-semibold text-[#0F172A]">bajada real</strong> cuando el
                precio actual cae de forma verificable frente a su mediana histórica reciente.
              </p>
            </section>

            <section className="space-y-2 text-sm leading-relaxed text-[#0F172A]">
              <h2 className="text-base font-bold text-[#0F172A]">
                3. Reglas del Optimizador de Canasta
              </h2>
              <p className="text-[#475569]">
                El optimizador de <strong className="font-semibold text-[#0F172A]">Mi Lista</strong>{" "}
                evalúa el costo total de tu compra tanto en una sola tienda como dividiéndola en
                hasta 4 supermercados. El cálculo respeta la regla comercial real:{" "}
                <strong className="font-semibold text-[#0F172A]">
                  no se acumulan promociones multi-unidad (p. ej. 2x1 o 3x2) con descuentos de
                  tarjetas afiliadas (Oh!, CMR, Cencosud)
                </strong>
                , aplicando en cada línea el menor precio válido según las tarjetas que indiques.
              </p>
              <p className="text-[#475569]">
                Cuando una tienda no confirma stock en línea (por ejemplo, Tottus en ciertos
                productos listados), mostramos una advertencia visible para que puedas decidir si la
                incluyes en tu cálculo.
              </p>
            </section>
          </>
        ) : null}

        {section === "privacidad" ? (
          <>
            <header className="space-y-2">
              <div className="inline-flex items-center gap-2 rounded-full bg-[#F0FDFA] px-3 py-1 text-xs font-semibold text-[#0F766E]">
                <Lock className="h-4 w-4" aria-hidden="true" />
                <span>Privacidad y datos locales</span>
              </div>
              <h1 className="text-2xl font-bold tracking-tight text-[#0F172A]">
                Política de Privacidad
              </h1>
              <p className="text-sm text-[#475569]">
                En CanastaPE puedes comparar precios y armar tu lista sin crear cuentas ni entregar
                datos personales.
              </p>
            </header>

            <section className="space-y-2 text-sm leading-relaxed">
              <h2 className="text-base font-bold text-[#0F172A]">
                Sin registro ni perfiles personales
              </h2>
              <p className="text-[#475569]">
                No solicitamos nombre, correo electrónico, documento de identidad ni datos bancarios
                para usar el buscador ni el optimizador de canasta.
              </p>
            </section>

            <section className="space-y-2 text-sm leading-relaxed">
              <h2 className="text-base font-bold text-[#0F172A]">
                Almacenamiento local (localStorage) y enlaces compartidos
              </h2>
              <p className="text-[#475569]">
                Tu lista de compras y preferencias de tarjetas se guardan únicamente en el
                almacenamiento local de tu navegador (<code className="text-[#0F172A]">canastape-basket</code>),
                almacenando identificadores de producto y cantidades sin guardar precios estáticos.
                Cuando eliges compartir tu lista por WhatsApp o copiar el enlace, la URL generada
                contiene solo los identificadores y cantidades de tu canasta.
              </p>
            </section>

            <section className="space-y-2 text-sm leading-relaxed">
              <h2 className="text-base font-bold text-[#0F172A]">
                Cookies técnicas y publicidad (Ley N.° 29733)
              </h2>
              <p className="text-[#475569]">
                Podemos utilizar cookies técnicas esenciales para el funcionamiento del sitio y
                servicios de medición o publicidad de terceros (como Google AdSense) bajo sus
                respectivas políticas de privacidad y opciones de consentimiento. Tratamos cualquier
                consulta enviada voluntariamente por correo conforme a la Ley N.° 29733, Ley de
                Protección de Datos Personales del Perú.
              </p>
            </section>
          </>
        ) : null}

        {section === "terminos" ? (
          <>
            <header className="space-y-2">
              <div className="inline-flex items-center gap-2 rounded-full bg-[#F0FDFA] px-3 py-1 text-xs font-semibold text-[#0F766E]">
                <Scale className="h-4 w-4" aria-hidden="true" />
                <span>Condiciones de servicio</span>
              </div>
              <h1 className="text-2xl font-bold tracking-tight text-[#0F172A]">
                Términos de Uso
              </h1>
              <p className="text-sm text-[#475569]">
                Condiciones aplicables al uso informativo de CanastaPE.
              </p>
            </header>

            <section className="space-y-2 text-sm leading-relaxed">
              <h2 className="text-base font-bold text-[#0F172A]">
                Plataforma independiente
              </h2>
              <p className="text-[#475569]">
                CanastaPE es una herramienta independiente de comparación e inteligencia de precios.{" "}
                <strong className="font-semibold text-[#0F172A]">
                  No tiene afiliación, patrocinio ni relación comercial oficial
                </strong>{" "}
                con Supermercados Peruanos S.A. (PlazaVea), Cencosud Retail Perú S.A. (Metro, Wong)
                ni Hipermercados Tottus S.A. Todas las marcas comerciales pertenecen a sus respectivos
                titulares.
              </p>
            </section>

            <section className="space-y-2 text-sm leading-relaxed">
              <h2 className="text-base font-bold text-[#0F172A]">
                Carácter referencial de precios y disponibilidad
              </h2>
              <p className="text-[#475569]">
                Los precios, promociones, precios con tarjeta y disponibilidad mostrados corresponden
                al último corte diario registrado y tienen fines exclusivamente informativos. El
                precio final, vigencia de promociones y stock real deben confirmarse directamente en
                el sitio web o tienda física del supermercado antes de completar tu compra.
              </p>
            </section>

            <section className="space-y-2 text-sm leading-relaxed">
              <h2 className="text-base font-bold text-[#0F172A]">Uso permitido</h2>
              <p className="text-[#475569]">
                El servicio está destinado al uso personal y no comercial de consumidores en el Perú.
                Queda prohibida la extracción automatizada abusiva o cualquier intento de alterar la
                disponibilidad de la plataforma.
              </p>
            </section>
          </>
        ) : null}

        {section === "contacto" ? (
          <>
            <header className="space-y-2">
              <div className="inline-flex items-center gap-2 rounded-full bg-[#F0FDFA] px-3 py-1 text-xs font-semibold text-[#0F766E]">
                <Mail className="h-4 w-4" aria-hidden="true" />
                <span>Atención y reportes</span>
              </div>
              <h1 className="text-2xl font-bold tracking-tight text-[#0F172A]">
                Contacto
              </h1>
              <p className="text-sm text-[#475569]">
                ¿Encontraste un precio desactualizado, un producto mal emparejado o tienes consultas
                sobre privacidad? Escríbenos.
              </p>
            </header>

            <section className="rounded-xl border border-slate-200 bg-slate-50 p-4 space-y-2">
              <p className="text-xs font-semibold uppercase tracking-wider text-[#475569]">
                Correo directo
              </p>
              <a
                href="mailto:contacto@canastape.com"
                className="inline-flex min-h-11 items-center gap-2 text-base font-bold text-[#0F766E] hover:underline"
              >
                <Mail className="h-4 w-4" aria-hidden="true" />
                <span>contacto@canastape.com</span>
              </a>
              <p className="text-xs text-[#475569]">
                Para reportar una diferencia de precio o emparejamiento, incluye el enlace del
                producto en CanastaPE y el supermercado correspondiente.
              </p>
            </section>
          </>
        ) : null}

        <div className="border-t border-slate-100 pt-4">
          <Link
            to="/"
            search={DEFAULT_HOME_SEARCH}
            className="inline-flex min-h-11 items-center rounded-lg bg-[#0F766E] px-4 text-sm font-semibold text-white hover:bg-[#0D5D57]"
          >
            Volver al comparador
          </Link>
        </div>
      </article>
    </div>
  );
}
