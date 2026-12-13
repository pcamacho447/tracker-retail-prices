import { Link } from "@tanstack/react-router";
import { Mail } from "lucide-react";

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
      "Cómo guarda CanastaPE tus datos en el navegador y qué se sincroniza al usar una cuenta.",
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
    <div className="mx-auto max-w-[68ch] space-y-8">
      <nav
        aria-label="Secciones informativas"
        className="flex flex-wrap gap-6 border-b border-[var(--hairline)]"
      >
        {NAV_ITEMS.map((item) => {
          const active = item.id === section;
          return (
            <Link
              key={item.id}
              to={item.to}
              aria-current={active ? "page" : undefined}
              className={`-mb-px inline-flex min-h-11 items-center border-b-2 text-sm transition-colors ${
                active
                  ? "border-[var(--ink)] font-medium text-[var(--ink)]"
                  : "border-transparent text-[var(--ink-muted)] hover:text-[var(--ink)]"
              }`}
            >
              {item.label}
            </Link>
          );
        })}
      </nav>

      <article className="space-y-8">
        {section === "metodologia" ? (
          <>
            <header className="space-y-2">
              <p className="text-[11px] font-medium uppercase tracking-wider text-[var(--ink-muted)]">
                Transparencia de precios
              </p>
              <h1 className="text-2xl font-semibold tracking-tight text-[var(--ink)]">
                Metodología de comparación y auditoría
              </h1>
              <p className="text-sm leading-7 text-[var(--ink-muted)]">
                Cómo recopilamos, auditamos y calculamos el ahorro real en supermercados del Perú.
              </p>
            </header>

            <section className="space-y-2 border-t border-[var(--hairline)] pt-6 text-sm leading-7 text-[var(--ink)]">
              <h2 className="text-base font-semibold text-[var(--ink)]">
                1. Cobertura diaria en 4 supermercados
              </h2>
              <p className="text-[var(--ink-muted)]">
                CanastaPE analiza diariamente los precios públicos publicados en línea por PlazaVea,
                Metro, Wong y Tottus, agrupando productos equivalentes por código GTIN y atributos
                estandarizados (marca, presentación y unidad de medida).
              </p>
            </section>

            <section className="space-y-2 border-t border-[var(--hairline)] pt-6 text-sm leading-7 text-[var(--ink)]">
              <h2 className="text-base font-semibold text-[var(--ink)]">
                2. Mediana de 30 días y detección de ofertas infladas
              </h2>
              <p className="text-[var(--ink-muted)]">
                Un precio tachado no siempre representa un descuento real. Para evitar ofertas
                infladas, comparamos el precio de venta actual contra la{" "}
                <strong className="font-semibold text-[var(--ink)]">mediana de los últimos 30 días</strong>{" "}
                observados en esa misma tienda. Solo marcamos una rebaja como{" "}
                <strong className="font-semibold text-[var(--ink)]">bajada real</strong> cuando el
                precio actual cae de forma verificable frente a su mediana histórica reciente.
              </p>
            </section>

            <section className="space-y-2 border-t border-[var(--hairline)] pt-6 text-sm leading-7 text-[var(--ink)]">
              <h2 className="text-base font-semibold text-[var(--ink)]">
                3. Reglas del Optimizador de Canasta
              </h2>
              <p className="text-[var(--ink-muted)]">
                El optimizador de <strong className="font-semibold text-[var(--ink)]">Mi Lista</strong>{" "}
                evalúa el costo total de tu compra tanto en una sola tienda como dividiéndola en
                hasta 4 supermercados. El cálculo respeta la regla comercial real:{" "}
                <strong className="font-semibold text-[var(--ink)]">
                  no se acumulan promociones multi-unidad (p. ej. 2x1 o 3x2) con descuentos de
                  tarjetas afiliadas (Oh!, CMR, Cencosud)
                </strong>
                , aplicando en cada línea el menor precio válido según las tarjetas que indiques.
              </p>
              <p className="text-[var(--ink-muted)]">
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
              <p className="text-[11px] font-medium uppercase tracking-wider text-[var(--ink-muted)]">
                Privacidad y datos locales
              </p>
              <h1 className="text-2xl font-semibold tracking-tight text-[var(--ink)]">
                Política de Privacidad
              </h1>
              <p className="text-sm leading-7 text-[var(--ink-muted)]">
                Puedes comparar precios y armar tu lista como invitado. Si creas una cuenta,
                puedes guardar listas y sincronizar tus datos.
              </p>
            </header>

            <section className="space-y-2 border-t border-[var(--hairline)] pt-6 text-sm leading-7">
              <h2 className="text-base font-semibold text-[var(--ink)]">
                Modo invitado y cuenta opcional
              </h2>
              <p className="text-[var(--ink-muted)]">
                No solicitamos nombre, correo electrónico, documento de identidad ni datos bancarios
                para usar el buscador ni el optimizador de canasta.
              </p>
              <p className="text-[var(--ink-muted)]">
                La cuenta usa tu correo, una contraseña almacenada como hash y un nombre opcional.
                Al ingresar, la lista, los favoritos, la despensa, las alertas y los programas de
                tarjetas de invitado se pueden incorporar a tu cuenta. Guardamos tu sesión en una
                cookie técnica que se elimina al cerrar sesión.
              </p>
            </section>

            <section className="space-y-2 border-t border-[var(--hairline)] pt-6 text-sm leading-7">
              <h2 className="text-base font-semibold text-[var(--ink)]">
                Almacenamiento local (localStorage) y enlaces compartidos
              </h2>
              <p className="text-[var(--ink-muted)]">
                Como invitado, tu lista de compras y tus preferencias de tarjetas se guardan en
                este navegador (<code className="text-[var(--ink)]">canastape-basket</code>). Para
                la lista guardamos los productos y sus cantidades. Si ingresas un correo para una
                alerta de invitado, se conserva en el navegador. Los enlaces compartidos por
                WhatsApp o por copia incluyen los identificadores, cantidades y programas de
                tarjetas seleccionados.
              </p>
            </section>

            <section className="space-y-2 border-t border-[var(--hairline)] pt-6 text-sm leading-7">
              <h2 className="text-base font-semibold text-[var(--ink)]">
                Cookies técnicas y publicidad (Ley N.° 29733)
              </h2>
              <p className="text-[var(--ink-muted)]">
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
              <p className="text-[11px] font-medium uppercase tracking-wider text-[var(--ink-muted)]">
                Condiciones de servicio
              </p>
              <h1 className="text-2xl font-semibold tracking-tight text-[var(--ink)]">
                Términos de Uso
              </h1>
              <p className="text-sm leading-7 text-[var(--ink-muted)]">
                Condiciones aplicables al uso informativo de CanastaPE.
              </p>
            </header>

            <section className="space-y-2 border-t border-[var(--hairline)] pt-6 text-sm leading-7">
              <h2 className="text-base font-semibold text-[var(--ink)]">
                Plataforma independiente
              </h2>
              <p className="text-[var(--ink-muted)]">
                CanastaPE es una herramienta independiente de comparación e inteligencia de precios.{" "}
                <strong className="font-semibold text-[var(--ink)]">
                  No tiene afiliación, patrocinio ni relación comercial oficial
                </strong>{" "}
                con Supermercados Peruanos S.A. (PlazaVea), Cencosud Retail Perú S.A. (Metro, Wong)
                ni Hipermercados Tottus S.A. Todas las marcas comerciales pertenecen a sus respectivos
                titulares.
              </p>
            </section>

            <section className="space-y-2 border-t border-[var(--hairline)] pt-6 text-sm leading-7">
              <h2 className="text-base font-semibold text-[var(--ink)]">
                Carácter referencial de precios y disponibilidad
              </h2>
              <p className="text-[var(--ink-muted)]">
                Los precios, promociones, precios con tarjeta y disponibilidad mostrados corresponden
                al último corte diario registrado y tienen fines exclusivamente informativos. El
                precio final, vigencia de promociones y stock real deben confirmarse directamente en
                el sitio web o tienda física del supermercado antes de completar tu compra.
              </p>
            </section>

            <section className="space-y-2 border-t border-[var(--hairline)] pt-6 text-sm leading-7">
              <h2 className="text-base font-semibold text-[var(--ink)]">Uso permitido</h2>
              <p className="text-[var(--ink-muted)]">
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
              <p className="text-[11px] font-medium uppercase tracking-wider text-[var(--ink-muted)]">
                Atención y reportes
              </p>
              <h1 className="text-2xl font-semibold tracking-tight text-[var(--ink)]">
                Contacto
              </h1>
              <p className="text-sm leading-7 text-[var(--ink-muted)]">
                ¿Encontraste un precio desactualizado, un producto mal emparejado o tienes consultas
                sobre privacidad? Escríbenos.
              </p>
            </header>

            <section className="space-y-2 border-t border-[var(--hairline)] pt-6">
              <p className="text-[11px] font-medium uppercase tracking-wider text-[var(--ink-muted)]">
                Correo directo
              </p>
              <a
                href="mailto:contacto@canastape.com"
                className="inline-flex min-h-11 items-center gap-2 text-base font-semibold text-[var(--ink)] underline underline-offset-4 hover:text-[var(--ink-muted)]"
              >
                <Mail className="h-4 w-4 text-[var(--ink-faint)]" aria-hidden="true" />
                <span>contacto@canastape.com</span>
              </a>
              <p className="text-xs leading-6 text-[var(--ink-muted)]">
                Para reportar una diferencia de precio o emparejamiento, incluye el enlace del
                producto en CanastaPE y el supermercado correspondiente.
              </p>
            </section>
          </>
        ) : null}

        <div className="border-t border-[var(--hairline)] pt-6">
          <Link
            to="/"
            search={DEFAULT_HOME_SEARCH}
            className="inline-flex min-h-10 items-center rounded-md border border-[var(--hairline-strong)] bg-transparent px-4 text-sm font-medium text-[var(--ink)] transition-colors hover:bg-[var(--surface-subtle)]"
          >
            Volver al comparador
          </Link>
        </div>
      </article>
    </div>
  );
}
