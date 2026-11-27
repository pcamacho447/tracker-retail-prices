# %% [markdown]
# # Precios de supermercados en Perú: competitividad, promociones, marca propia y dinámica
#
# **Tracker retail PE · capas de identidad canónica (E1.7) y equivalentes sin marca (E1.8) · v0.1.8**
#
# Este notebook es la fuente ejecutable y reproducible del reporte
# [`docs/analisis/reporte-precios-retail-pe.md`](../docs/analisis/reporte-precios-retail-pe.md).
# Todas las cifras del reporte se exportan a `docs/analisis/assets/cifras.json` desde aquí.
#
# | Pregunta | Sección |
# |---|---|
# | ¿Qué tan completo y confiable es el dataset y la cobertura de identidad/equivalentes? | §1 |
# | ¿Qué cadena es más barata en **el mismo producto**? ¿Metro y Wong cobran igual? | §2 |
# | ¿Cómo cambian los precios con descuentos y tarjetas (Oh!, CMR, Cencosud)? | §3 |
# | ¿Cuánto cuesta la **canasta sin marca** por kg/L/u y cuánto ahorra la **marca propia**? | §4 |
# | ¿Qué tan dinámicos son los precios en las capturas recientes? | §5 |
# | Canasta INEI, promociones multicombo y corte Black Friday (`27 nov`) | §6 |
# | Visualizaciones interactivas (Plotly) y exportación de cifras | §7 |
#
# **Reglas metodológicas fijas**
# 1. Solo lectura sobre `historial.duckdb` (`read_only=True`) y PostgreSQL (`default_transaction_read_only=on`).
# 2. **Canal propio estricto**: `NOT COALESCE(es_marketplace, false)` en todo el estudio (Plaza Vea es ~78 % marketplace).
# 3. Unidad de análisis = producto canónico (`trade_item_id`) × tienda, no filas SKU-día (evita pseudo-replicación).
# 4. Pruebas no paramétricas, tamaños de efecto con IC 95 % bootstrap y corrección de multiplicidad (Holm).
# 5. Hallazgos exploratorios rotulados como tales; ninguna afirmación causal.

# %%
from __future__ import annotations

import json
import os
import platform
import sys
import warnings
from importlib.metadata import version as _v
from pathlib import Path

import matplotlib as mpl

if "ipykernel" not in sys.modules:  # ejecución como script plano
    mpl.use("Agg")

import duckdb
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import plotly.io as pio
import seaborn as sns
from IPython.display import Markdown, display
from matplotlib.ticker import FuncFormatter, PercentFormatter
from scipy import stats
from statsmodels.stats.multitest import multipletests

warnings.filterwarnings("ignore", category=FutureWarning)
pd.set_option("display.max_columns", 40)
pd.set_option("display.width", 200)
pd.set_option("display.max_colwidth", 70)

SEED = 20261126
RNG = np.random.default_rng(SEED)
N_BOOT = 10_000

REPO = next(p for p in [Path.cwd(), *Path.cwd().parents] if (p / "Makefile").exists() and (p / "scripts").exists())
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
from scripts.analisis.canasta_ponderada import comparar_canasta_lider_vs_propia
from scripts.matching.promociones import parse_promocion_texto
_DB_LOCAL = REPO / "data" / "historial.duckdb"
_DB_DEF = _DB_LOCAL if _DB_LOCAL.exists() else Path("/home/balonzifer/projects/tracker_retail_prices/data/historial.duckdb")
DB = Path(os.environ.get("RETAIL_HISTORIAL_DB", str(_DB_DEF)))
ASSETS = REPO / "docs" / "analisis" / "assets"
ASSETS.mkdir(parents=True, exist_ok=True)

con = duckdb.connect(str(DB), read_only=True)


def sql(q: str, **params) -> pd.DataFrame:
    """Consulta DuckDB (solo lectura) con parámetros nombrados `$nombre`."""
    return con.execute(q, params or None).df()


# Paleta fija por cadena (color + orden + etiqueta) usada en TODOS los gráficos
CADENAS = ["plazavea", "metro", "wong", "tottus"]
ETQ = {"plazavea": "Plaza Vea", "metro": "Metro", "wong": "Wong", "tottus": "Tottus"}
COLOR = {"plazavea": "#C8102E", "metro": "#D99A00", "wong": "#2E7D32", "tottus": "#1F5AA6"}
COLOR_ETQ = {ETQ[k]: v for k, v in COLOR.items()}
GRUPO = {"plazavea": "SPSA (Intercorp)", "metro": "Cencosud", "wong": "Cencosud", "tottus": "Falabella"}
TARJETA = {"plazavea": "Oh!", "metro": "Cencosud", "wong": "Cencosud / Wong Prime", "tottus": "CMR"}

sns.set_theme(style="whitegrid", context="notebook", font="DejaVu Sans")
mpl.rcParams.update({
    "figure.dpi": 110, "savefig.dpi": 300, "axes.titleweight": "bold", "axes.titlesize": 12,
    "axes.spines.top": False, "axes.spines.right": False, "legend.frameon": False,
})
pio.renderers.default = "plotly_mimetype+notebook_connected"
pio.templates.default = "plotly_white"

CIFRAS: dict[str, object] = {}


def cifra(clave: str, valor, nd: int | None = None):
    """Registra una cifra para el reporte (exportada a cifras.json en §6)."""
    if isinstance(valor, (np.integer,)):
        valor = int(valor)
    elif isinstance(valor, (np.floating, float)):
        valor = None if not np.isfinite(float(valor)) else round(float(valor), nd if nd is not None else 4)
    CIFRAS[clave] = valor
    return valor


def guardar_fig(fig, nombre: str):
    ruta = ASSETS / f"{nombre}.png"
    fig.savefig(ruta, dpi=300, bbox_inches="tight", facecolor="white")
    plt.show()
    plt.close(fig)
    print(f"→ guardado {ruta.relative_to(REPO)}")


def guardar_plotly(fig, nombre: str, ancho: int = 1200, alto: int = 720):
    html, png = ASSETS / f"{nombre}.html", ASSETS / f"{nombre}.png"
    fig.write_html(html, include_plotlyjs="cdn", full_html=True)
    fig.write_image(png, width=ancho, height=alto, scale=2)
    fig.show()
    print(f"→ guardado {html.relative_to(REPO)} y {png.relative_to(REPO)}")


def pct(x, nd=1):
    return f"{x * 100:.{nd}f} %"


def boot_ci(x, fn=np.median, n=N_BOOT, alpha=0.05, rng=None):
    """IC percentil bootstrap (remuestreo de unidades independientes) para un estadístico."""
    x = np.asarray(x, dtype=float)
    x = x[np.isfinite(x)]
    rng = rng or np.random.default_rng(SEED)
    idx = rng.integers(0, len(x), size=(n, len(x)))
    est = np.apply_along_axis(fn, 1, x[idx]) if fn is not np.median else np.median(x[idx], axis=1)
    return float(fn(x)), float(np.quantile(est, alpha / 2)), float(np.quantile(est, 1 - alpha / 2))


entorno = {
    "python": platform.python_version(),
    **{p: _v(p) for p in ["duckdb", "pandas", "numpy", "scipy", "statsmodels", "matplotlib", "seaborn", "plotly", "kaleido"]},
    "db": str(DB), "semilla": SEED, "bootstrap": N_BOOT,
}
pd.Series(entorno, name="valor").to_frame()

# %% [markdown]
# ## §1. Auditoría del dataset y cobertura de las capas E1.7 / E1.8
#
# ### 1.1 Volumen, calendario de capturas y separación canal propio vs. marketplace

# %%
FECHAS = sql("SELECT DISTINCT dt FROM precios ORDER BY dt")["dt"].dt.date.tolist()
ULT = FECHAS[-1]
print("Capturas:", [str(d) for d in FECHAS])
huecos = [(str(a), str(b), (b - a).days) for a, b in zip(FECHAS[:-1], FECHAS[1:]) if (b - a).days > 1]
print("Huecos entre capturas (>1 día):", huecos)

tot = sql("""
    SELECT count(*) AS filas,
           count(DISTINCT retailer || '|' || sku_id) AS skus_distintos,
           count(*) FILTER (WHERE NOT coalesce(es_marketplace, false)) AS filas_propio,
           count(*) FILTER (WHERE es_marketplace) AS filas_marketplace,
           count(*) FILTER (WHERE es_marketplace IS NULL) AS filas_mkt_nulo
    FROM precios
""").iloc[0]
n_productos = int(sql("SELECT count(*) AS n FROM productos")["n"].iloc[0])
n_bridge = int(sql("SELECT count(*) AS n FROM bridge_sku_trade_item")["n"].iloc[0])
cifra("n_capturas", len(FECHAS)); cifra("fecha_ini", str(FECHAS[0])); cifra("fecha_fin", str(ULT))
cifra("filas_precios", int(tot.filas)); cifra("skus_en_precios", int(tot.skus_distintos))
cifra("skus_catalogo_productos", n_productos); cifra("skus_bridge_vigente", n_bridge)
cifra("filas_propio", int(tot.filas_propio)); cifra("filas_marketplace", int(tot.filas_marketplace))
cifra("filas_mkt_nulo", int(tot.filas_mkt_nulo))
tot.to_frame("valor").T.assign(skus_catalogo=n_productos, skus_bridge=n_bridge)

# %%
cobertura = sql("""
    SELECT retailer,
           count(DISTINCT dt) AS capturas,
           count(*) AS filas,
           count(*) FILTER (WHERE NOT coalesce(es_marketplace, false)) AS filas_propio,
           count(*) FILTER (WHERE es_marketplace) AS filas_mkt,
           count(DISTINCT sku_id) FILTER (WHERE NOT coalesce(es_marketplace, false)) AS skus_propio,
           count(*) FILTER (WHERE NOT coalesce(es_marketplace, false) AND selling_price > 0) AS filas_propio_val,
           count(*) FILTER (WHERE NOT coalesce(es_marketplace, false) AND selling_price > 0 AND card_price > 0 AND card_price < selling_price - 0.005) AS filas_propio_tarjeta,
           count(*) FILTER (WHERE NOT coalesce(es_marketplace, false) AND selling_price > 0 AND list_price > selling_price + 0.005) AS filas_propio_desc
    FROM precios GROUP BY retailer
""").set_index("retailer").reindex(CADENAS)
cobertura["pct_marketplace"] = cobertura.filas_mkt / cobertura.filas
cobertura["skus_propio_por_captura"] = (cobertura.filas_propio / cobertura.capturas).round(0)
cobertura["pct_con_tarjeta"] = cobertura.filas_propio_tarjeta / cobertura.filas_propio_val
cobertura["pct_con_descuento"] = cobertura.filas_propio_desc / cobertura.filas_propio_val
for r in CADENAS:
    cifra(f"pct_marketplace_{r}", cobertura.loc[r, "pct_marketplace"])
    cifra(f"skus_propio_{r}", int(cobertura.loc[r, "skus_propio"]))
    cifra(f"skus_propio_por_captura_{r}", int(cobertura.loc[r, "skus_propio_por_captura"]))
    cifra(f"pct_tarjeta_{r}", cobertura.loc[r, "pct_con_tarjeta"])
cobertura.style.format({"pct_marketplace": "{:.1%}", "pct_con_tarjeta": "{:.2%}", "pct_con_descuento": "{:.1%}",
                        "skus_propio_por_captura": "{:,.0f}"}, thousands=",")

# %%
diario = sql("""
    SELECT dt, retailer,
           count(*) FILTER (WHERE NOT coalesce(es_marketplace, false)) AS propio,
           count(*) FILTER (WHERE es_marketplace) AS marketplace
    FROM precios GROUP BY ALL ORDER BY dt, retailer
""")
diario["dt"] = pd.to_datetime(diario["dt"])

fig, axes = plt.subplots(1, 2, figsize=(13, 4.6), gridspec_kw={"width_ratios": [1.6, 1]}, layout="constrained")
ax = axes[0]
for r in CADENAS:
    d = diario[diario.retailer == r]
    ax.plot(d.dt, d.propio, marker="o", color=COLOR[r], lw=2)
    ax.annotate(ETQ[r], (d.dt.iloc[-1], d.propio.iloc[-1]), xytext=(6, 0), textcoords="offset points",
                color=COLOR[r], fontweight="bold", va="center")
ax.set(title="SKUs de canal propio observados por captura", ylabel="SKUs (filas) por captura", xlabel=None, ylim=(0, None))
ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.0f}"))
ax.set_xticks(pd.to_datetime([str(d) for d in FECHAS]))
ax.set_xticklabels([d.strftime("%d/%m") for d in pd.to_datetime([str(d) for d in FECHAS])], rotation=0)
for a, b, _ in huecos:
    ax.axvspan(pd.Timestamp(a) + pd.Timedelta(hours=12), pd.Timestamp(b) - pd.Timedelta(hours=12), color="0.9", zorder=0)
ax.text(0.01, 0.03, "zonas grises = días sin captura", transform=ax.transAxes, fontsize=8, color="0.4")
ax = axes[1]
comp = cobertura[["filas_propio", "filas_mkt"]].div(cobertura.filas, axis=0)
y = np.arange(len(CADENAS))
ax.barh(y, comp.filas_propio, color=[COLOR[r] for r in CADENAS], label="Canal propio")
ax.barh(y, comp.filas_mkt, left=comp.filas_propio, color="0.82", label="Marketplace")
ax.set_yticks(y, [ETQ[r] for r in CADENAS]); ax.invert_yaxis()
ax.xaxis.set_major_formatter(PercentFormatter(1)); ax.set_xlim(0, 1)
for i, r in enumerate(CADENAS):
    ax.text(0.02, i, f"{comp.filas_propio.iloc[i]:.0%} propio", va="center", color="white", fontweight="bold", fontsize=9)
    if comp.filas_mkt.iloc[i] > 0.05:
        ax.text(0.98, i, f"{comp.filas_mkt.iloc[i]:.0%} marketplace", va="center", ha="right", fontsize=9)
ax.set(title=f"Composición de filas ({len(FECHAS)} capturas)", xlabel=None)
fig.suptitle("Fig. 1 — Cobertura del tracker: canal propio estable; Plaza Vea dominado por marketplace", fontweight="bold", x=0.01, ha="left")
guardar_fig(fig, "fig01_cobertura")

# %% [markdown]
# ### 1.2 Cobertura de identidad canónica (E1.7/E1.8): niveles de match y productos comparables

# %%
niveles = sql("""
    WITH ult AS (
        SELECT DISTINCT retailer, sku_id FROM precios
        WHERE dt = $ult AND NOT coalesce(es_marketplace, false)
    )
    SELECT u.retailer, coalesce(b.match_method, 'SIN_BRIDGE') AS nivel, count(*) AS skus
    FROM ult u LEFT JOIN bridge_sku_trade_item b USING (retailer, sku_id)
    GROUP BY ALL
""", ult=ULT)
tab_niv = niveles.pivot_table(index="retailer", columns="nivel", values="skus", fill_value=0).loc[CADENAS]
tab_niv["total"] = tab_niv.sum(axis=1)
tab_niv["pct_confirmado"] = tab_niv[[c for c in ["N1", "N1b", "N2", "H"] if c in tab_niv]].sum(axis=1) / tab_niv.total
for r in CADENAS:
    cifra(f"pct_confirmado_{r}", tab_niv.loc[r, "pct_confirmado"])
cifra("pct_confirmado_total", tab_niv[[c for c in ["N1", "N1b", "N2", "H"] if c in tab_niv]].values.sum() / tab_niv.total.sum())
glob_niv = sql("SELECT match_method, count(*) AS skus FROM bridge_sku_trade_item GROUP BY 1 ORDER BY 2 DESC")
for _, row in glob_niv.iterrows():
    cifra(f"bridge_{row.match_method}", int(row.skus))
display(glob_niv)
tab_niv.style.format({"pct_confirmado": "{:.1%}"}, thousands=",")

# %%
# `mismo_producto` (vista Gold) NO filtra marketplace → se reconstruye la versión canal propio y se comparan.
BASE_MP = """
    SELECT p.dt, b.trade_item_id, p.retailer, min(p.selling_price) AS precio, count(*) AS n_skus,
           any_value(b.match_method) AS nivel
    FROM precios p
    JOIN bridge_sku_trade_item b USING (retailer, sku_id)
    WHERE NOT coalesce(p.es_marketplace, false) AND p.selling_price > 0
    GROUP BY ALL
"""
mp_cnt = sql(f"""
    WITH base AS ({BASE_MP}),
    ti AS (SELECT dt, trade_item_id, count(DISTINCT retailer) AS n FROM base GROUP BY ALL),
    vista AS (SELECT dt, n_tiendas AS n, count(*) AS c FROM mismo_producto GROUP BY ALL)
    SELECT t.dt, t.n AS n_tiendas, count(*) AS propio,
           (SELECT c FROM vista v WHERE v.dt = t.dt AND v.n = t.n) AS vista_gold
    FROM ti t WHERE t.n >= 2 GROUP BY ALL ORDER BY 1, 2
""")
mp_piv = mp_cnt.pivot_table(index="dt", columns="n_tiendas", values=["propio", "vista_gold"])
mp_piv.index = mp_piv.index.date
ult_mp = mp_cnt[mp_cnt.dt.dt.date == ULT].set_index("n_tiendas")
for k in [2, 3, 4]:
    cifra(f"mp_{k}tiendas_propio_ult", int(ult_mp.loc[k, "propio"]))
    cifra(f"mp_{k}tiendas_vista_ult", int(ult_mp.loc[k, "vista_gold"]))
dup = sql(f"WITH base AS ({BASE_MP}) SELECT count(*) AS n FROM base WHERE n_skus > 1")["n"].iloc[0]
dup_ult = sql(f"WITH base AS ({BASE_MP}) SELECT count(*) AS n FROM base WHERE n_skus > 1 AND dt = $ult", ult=ULT)["n"].iloc[0]
cifra("dup_sku_por_trade_item_total", int(dup)); cifra("dup_sku_por_trade_item_ult", int(dup_ult))
print(f"Combinaciones (día, trade item, tienda) con >1 SKU propio: {dup:,} en {len(FECHAS)} capturas ({dup_ult} el {ULT}); se usa el mínimo.")
mp_piv

# %% [markdown]
# ### 1.3 Cobertura de `equivalentes` (grupos de comparación sin marca, E1.8.5)

# %%
eq_cov = sql("""
    SELECT category_id AS macro, count(DISTINCT split_part(group_code, ':', 1)) AS tipos,
           count(DISTINCT group_code) AS grupos, count(DISTINCT trade_item_id) AS trade_items,
           count(*) FILTER (WHERE dt = $ult) AS filas_ult
    FROM equivalentes GROUP BY 1 ORDER BY grupos DESC
""", ult=ULT)
eq_tot = sql("""
    SELECT count(DISTINCT split_part(group_code, ':', 1)) AS tipos, count(DISTINCT category_id) AS macros,
           count(DISTINCT group_code) AS grupos, count(DISTINCT trade_item_id) AS trade_items, count(*) AS filas
    FROM equivalentes
""").iloc[0]
dim_cg = int(sql("SELECT count(*) AS n FROM dim_comparison_group")["n"].iloc[0])
ti_asig = int(sql("SELECT count(DISTINCT trade_item_id) AS n FROM bridge_trade_item_comparison_group")["n"].iloc[0])
eq_unid = sql("SELECT comparison_unit, count(DISTINCT group_code) AS grupos FROM equivalentes GROUP BY 1 ORDER BY 2 DESC")
eq_nt = sql("SELECT n_tiendas_grupo, count(DISTINCT group_code) AS grupos FROM equivalentes WHERE dt = $ult GROUP BY 1 ORDER BY 1", ult=ULT)
for k, v in eq_tot.items():
    cifra(f"eq_{k}", int(v))
cifra("eq_grupos_dim", dim_cg); cifra("eq_trade_items_asignados", ti_asig)
for _, row in eq_unid.iterrows():
    cifra(f"eq_grupos_unidad_{row.comparison_unit}", int(row.grupos))
for _, row in eq_nt.iterrows():
    cifra(f"eq_grupos_{int(row.n_tiendas_grupo)}tiendas_ult", int(row.grupos))
print(f"dim_comparison_group: {dim_cg} grupos | trade items asignados: {ti_asig:,} | con precio observado: {int(eq_tot.trade_items):,}")
display(eq_unid.set_index("comparison_unit").T)
display(eq_nt.set_index("n_tiendas_grupo").T)
eq_cov

# %% [markdown]
# ### 1.4 Cola de revisión humana (PostgreSQL `retail_intel`, solo lectura)
#
# Se consulta la cola `match_review_queue` en una sesión con `default_transaction_read_only=on`. Si la base no está
# disponible, la celda degrada a un aviso sin afectar el resto del análisis.

# %%
def leer_env(ruta=Path.home() / ".config" / "retail-intel-pe" / "env") -> dict:
    env = {}
    if ruta.exists():
        for ln in ruta.read_text().splitlines():
            if "=" in ln and not ln.strip().startswith("#"):
                k, v = ln.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    return env


cola = None
try:
    import psycopg2

    _env = leer_env()
    with psycopg2.connect(dbname=_env.get("PGDATABASE", "retail_intel"), port=int(_env.get("PGPORT", 5433)),
                          options="-c default_transaction_read_only=on", connect_timeout=5) as pg:
        cola = pd.read_sql("""
            SELECT reason, status, retailer, count(*) AS n
            FROM match_review_queue GROUP BY 1, 2, 3 ORDER BY 1, 2, 3
        """, pg)
        log = pd.read_sql("SELECT final_decision, count(*) AS n FROM match_review_log GROUP BY 1 ORDER BY 2 DESC", pg)
except Exception as e:  # noqa: BLE001
    print(f"PostgreSQL no disponible ({type(e).__name__}); se omite la auditoría de cola.")

if cola is not None:
    cola_piv = cola.pivot_table(index=["reason", "status"], columns="retailer", values="n", fill_value=0, aggfunc="sum")
    cola_piv["total"] = cola_piv.sum(axis=1)
    pend_n3 = cola[(cola.reason == "abstencion_n3") & (cola.status == "pending")]
    cifra("cola_abstencion_n3_pendiente", int(pend_n3.n.sum()))
    cifra("cola_abstencion_n3_pendiente_tottus", int(pend_n3[pend_n3.retailer == "tottus"].n.sum()))
    cifra("cola_pendiente_total", int(cola[cola.status == "pending"].n.sum()))
    for _, row in log.iterrows():
        cifra(f"revision_humana_{row.final_decision}", int(row.n))
    display(log)
    display(cola_piv)

# %% [markdown]
# ## §2. Competitividad en productos idénticos (`mismo_producto`, canal propio)
#
# Se construye el panel de precios por **unidad canónica** (`trade_item_id × retailer`):
# precio diario = mínimo de `selling_price` entre los SKUs propios de esa tienda ese día;
# precio del estudio = mediana sobre los días observados (exigiendo ≥ 4 capturas;
# se verifica sensibilidad con la última captura y con la mediana entre SKUs).

# %%
DIARIO_TI = sql(f"""
    WITH base AS ({BASE_MP})
    SELECT dt, trade_item_id, retailer, precio, nivel FROM base
""")
MED_TI = (
    DIARIO_TI.groupby(["trade_item_id", "retailer"], as_index=False)
    .agg(precio=("precio", "median"), nd=("dt", "nunique"), nivel=("nivel", "first"))
)
MED_4D = MED_TI[MED_TI.nd >= 4].copy()
W_ALL = MED_4D.pivot(index="trade_item_id", columns="retailer", values="precio")[CADENAS]
W_B4 = W_ALL.dropna().copy()
W_B4_25 = (
    DIARIO_TI[DIARIO_TI.dt.dt.date == ULT]
    .pivot(index="trade_item_id", columns="retailer", values="precio")[CADENAS]
    .dropna()
)
cifra("n_ti_b4_mediana", len(W_B4))
cifra("n_ti_b4_25nov", len(W_B4_25))
cifra("n_ti_ge2", int((W_ALL.notna().sum(axis=1) >= 2).sum()))

costo_b4 = W_B4.sum()
idx_b4 = (costo_b4 / costo_b4["plazavea"] * 100).round(2)
for r in CADENAS:
    cifra(f"costo_b4_{r}", costo_b4[r], 2)
    cifra(f"indice_b4_dutot_{r}", idx_b4[r], 2)

# Omnibus Friedman + Kendall W sobre log-precios en la canasta B4
stat_friedman, p_friedman = stats.friedmanchisquare(*(np.log(W_B4[r]) for r in CADENAS))
kendall_w = stat_friedman / (len(W_B4) * (len(CADENAS) - 1))
cifra("friedman_chi2", stat_friedman, 2)
cifra("friedman_p", p_friedman, 6)
cifra("kendall_w", kendall_w, 4)
print(f"Canasta B4: n={len(W_B4)} ({ULT}: {len(W_B4_25)}) | Friedman χ²(3)={stat_friedman:.2f}, p={p_friedman:.2e}, W={kendall_w:.4f}")
pd.DataFrame({"costo_total_S": costo_b4.round(2), "indice_plazavea_100": idx_b4})

# %%
# Pruebas pareadas (6 pares en B4): Jevons G con IC 95% BCa, mediana, Wilcoxon (pratt) + Holm, signo, rango-biserial
def _rank_biserial(d: np.ndarray) -> float:
    nz = d[d != 0]
    if len(nz) == 0:
        return 0.0
    rk = stats.rankdata(np.abs(nz))
    tp, tm = rk[nz > 0].sum(), rk[nz < 0].sum()
    return float((tp - tm) / (tp + tm))


def _boot_bca(d: np.ndarray, stat_fn) -> tuple[float, float, float]:
    d = np.asarray(d, dtype=float)
    est = float(stat_fn(d))
    if np.allclose(d, d[0]):
        return est, est, est
    method = "BCa" if stat_fn is np.mean else "percentile"
    res = stats.bootstrap((d,), stat_fn, n_resamples=N_BOOT, method=method, confidence_level=0.95, random_state=np.random.default_rng(SEED))
    return est, float(res.confidence_interval.low), float(res.confidence_interval.high)


filas_pares = []
for i, a in enumerate(CADENAS):
    for b in CADENAS[i + 1:]:
        d_log = np.round(np.log(W_B4[a].to_numpy() / W_B4[b].to_numpy()), 10)
        g_est, g_lo, g_hi = _boot_bca(d_log, np.mean)
        m_est, m_lo, m_hi = _boot_bca(d_log, np.median)
        w_res = stats.wilcoxon(d_log, zero_method="pratt", correction=False, alternative="two-sided", method="approx")
        n_pos, n_neg, n_eq = int((d_log > 0).sum()), int((d_log < 0).sum()), int((d_log == 0).sum())
        p_signo = stats.binomtest(n_pos, n_pos + n_neg, 0.5).pvalue if (n_pos + n_neg) > 0 else 1.0
        filas_pares.append({
            "par": f"{ETQ[a]} vs {ETQ[b]}", "a": a, "b": b, "n": len(d_log),
            "jevons_pct": np.expm1(g_est) * 100, "ic95_lo": np.expm1(g_lo) * 100, "ic95_hi": np.expm1(g_hi) * 100,
            "mediana_pct": np.expm1(m_est) * 100, "med_lo": np.expm1(m_lo) * 100, "med_hi": np.expm1(m_hi) * 100,
            "pct_a_barato": n_neg / len(d_log) * 100, "pct_igual": n_eq / len(d_log) * 100, "pct_a_caro": n_pos / len(d_log) * 100,
            "r_rb": _rank_biserial(d_log), "p_wilcoxon": float(w_res.pvalue), "p_signo": float(p_signo),
        })

pares_b4 = pd.DataFrame(filas_pares)
pares_b4["p_holm"] = multipletests(pares_b4["p_wilcoxon"], method="holm")[1]
for _, row in pares_b4.iterrows():
    k = f"{row.a}_{row.b}"
    cifra(f"b4_jevons_{k}", row.jevons_pct, 2)
    cifra(f"b4_pholm_{k}", row.p_holm, 6)
    cifra(f"b4_rrb_{k}", row.r_rb, 3)
pares_b4.drop(columns=["a", "b"]).round(3)

# %%
# Modelo Country-Product-Dummy (CPD) sobre TODOS los productos compartidos (>=2 tiendas), SE cluster por trade_item_id
import statsmodels.formula.api as smf

df_ge2 = MED_4D.copy()
cnt_ti = df_ge2.groupby("trade_item_id")["retailer"].nunique()
df_ge2 = df_ge2[df_ge2.trade_item_id.isin(cnt_ti[cnt_ti >= 2].index)].copy()
df_ge2["lp"] = np.log(df_ge2["precio"])

# Efecto fijo por trade_item (demeaning exacto within-item + SE clusterizados por producto; idéntico a OLS con dummies)
ti_mean = df_ge2.groupby("trade_item_id")["lp"].transform("mean")
ret_dummies = pd.get_dummies(df_ge2["retailer"], dtype=float)[["metro", "wong", "tottus"]]
ret_dm = ret_dummies - ret_dummies.groupby(df_ge2["trade_item_id"]).transform("mean")
y_dm = df_ge2["lp"] - ti_mean
import statsmodels.api as sm
# Ajuste por grados de libertad de los efectos fijos absorbidos: statsmodels usa (N-1)/(N-k) y el modelo completo tiene (N-G_ti-k)
cpd_fit = sm.OLS(y_dm, ret_dm).fit(cov_type="cluster", cov_kwds={"groups": df_ge2["trade_item_id"]})
G_ti = df_ge2["trade_item_id"].nunique()
k_dof = (len(df_ge2) - 3) / (len(df_ge2) - G_ti - 3)
cpd_res = pd.DataFrame({
    "beta": cpd_fit.params,
    "se_cluster": cpd_fit.bse * np.sqrt(k_dof),
})
cpd_res["diff_vs_plazavea_pct"] = np.expm1(cpd_res["beta"]) * 100
cpd_res["ic95_lo"] = np.expm1(cpd_res["beta"] - 1.96 * cpd_res["se_cluster"]) * 100
cpd_res["ic95_hi"] = np.expm1(cpd_res["beta"] + 1.96 * cpd_res["se_cluster"]) * 100
for r in ["metro", "wong", "tottus"]:
    cifra(f"cpd_diff_{r}_pct", cpd_res.loc[r, "diff_vs_plazavea_pct"], 2)
    cifra(f"cpd_lo_{r}_pct", cpd_res.loc[r, "ic95_lo"], 2)
    cifra(f"cpd_hi_{r}_pct", cpd_res.loc[r, "ic95_hi"], 2)
cifra("cpd_n_obs", len(df_ge2)); cifra("cpd_n_items", G_ti)
print(f"CPD (n_items={G_ti:,}, n_obs={len(df_ge2):,}; referencia = Plaza Vea = 0%):")
cpd_res.round(3)

# %%
# Matriz pareada 4x4 descriptiva (todos los pares disponibles por pareja de tiendas) + TOST Metro vs Wong
mat_gap = pd.DataFrame(0.0, index=[ETQ[r] for r in CADENAS], columns=[ETQ[r] for r in CADENAS])
mat_n = pd.DataFrame(0, index=[ETQ[r] for r in CADENAS], columns=[ETQ[r] for r in CADENAS])
mat_id = pd.DataFrame(100.0, index=[ETQ[r] for r in CADENAS], columns=[ETQ[r] for r in CADENAS])
for a in CADENAS:
    for b in CADENAS:
        if a == b:
            mat_n.loc[ETQ[a], ETQ[b]] = int(W_ALL[a].notna().sum())
            continue
        par = W_ALL[[a, b]].dropna()
        d_log = np.round(np.log(par[a] / par[b]), 10)
        mat_gap.loc[ETQ[a], ETQ[b]] = np.expm1(d_log.mean()) * 100
        mat_n.loc[ETQ[a], ETQ[b]] = len(par)
        mat_id.loc[ETQ[a], ETQ[b]] = (d_log == 0).mean() * 100

from statsmodels.stats.weightstats import ttost_paired

mw = W_ALL[["metro", "wong"]].dropna()
lm, lw = np.log(mw["metro"].to_numpy()), np.log(mw["wong"].to_numpy())
p_tost1, _, _ = ttost_paired(lm, lw, np.log(0.99), np.log(1.01))
p_tost2, _, _ = ttost_paired(lm, lw, np.log(0.98), np.log(1.02))
d_mw = np.round(lm - lw, 10)
mw_ident = float((d_mw == 0).mean() * 100)
mw_1pct = float((np.abs(np.expm1(d_mw)) <= 0.01).mean() * 100)
mw_g = float(np.expm1(d_mw.mean()) * 100)
cifra("mw_n", len(mw)); cifra("mw_ident_pct", mw_ident, 1); cifra("mw_1pct_pct", mw_1pct, 1)
cifra("mw_jevons_pct", mw_g, 2); cifra("mw_tost1_p", float(p_tost1), 6); cifra("mw_tost2_p", float(p_tost2), 6)
print(f"Metro vs Wong (n={len(mw):,}): idénticos={mw_ident:.1f} %, dentro ±1%={mw_1pct:.1f} %, G={mw_g:+.2f} %, TOST ±1% p={p_tost1:.2e}")

fig, axes = plt.subplots(1, 2, figsize=(13, 4.8), gridspec_kw={"width_ratios": [1, 1.15]}, layout="constrained")
annot = mat_gap.copy().astype(str)
for r in mat_gap.index:
    for c in mat_gap.columns:
        annot.loc[r, c] = f"{mat_gap.loc[r, c]:+.1f}%\n(n={mat_n.loc[r, c]:,})" if r != c else f"n={mat_n.loc[r, c]:,}"
sns.heatmap(mat_gap, annot=annot, fmt="", cmap="RdBu_r", center=0, vmin=-8, vmax=8, linewidths=0.8, ax=axes[0],
            cbar_kws={"label": "Brecha geométrica fila vs. columna (%)"})
axes[0].set_title("Matriz pareada 4×4 (todos los productos compartidos)")

# Panel B: distribución del log-ratio respecto al promedio geométrico en B4 (excluyendo empates exactos solo en anotación)
b4_rel = (np.log(W_B4).sub(np.log(W_B4).mean(axis=1), axis=0)).apply(np.expm1) * 100
b4_long = b4_rel.melt(var_name="retailer", value_name="desv_pct")
b4_long["cadena"] = b4_long["retailer"].map(ETQ)
sns.boxplot(data=b4_long, x="cadena", y="desv_pct", hue="cadena", palette=COLOR_ETQ, legend=False,
            showfliers=False, width=0.5, ax=axes[1])
sns.stripplot(data=b4_long.sample(min(len(b4_long), 600), random_state=SEED), x="cadena", y="desv_pct",
              color="0.25", alpha=0.2, size=2.5, jitter=0.22, ax=axes[1])
axes[1].axhline(0, color="0.3", ls="--", lw=1)
axes[1].set(title=f"Desviación vs. media geométrica del producto (B4, n={len(W_B4)})", xlabel=None, ylabel="Diferencia vs. media del producto (%)", ylim=(-35, 35))
fig.suptitle("Fig. 2 — Plaza Vea y Tottus lideran precio en productos idénticos; Metro y Wong cobran casi igual", fontweight="bold", x=0.01, ha="left")
guardar_fig(fig, "fig02_mismo_producto_matriz_y_dist")

# %%
# Inspección de outliers / posibles falsos matches en productos >=2 tiendas (max/min > 2.0)
outliers = sql("""
    WITH d AS (
        SELECT p.dt, p.retailer, b.trade_item_id, min(p.selling_price) pr
        FROM precios p JOIN bridge_sku_trade_item b USING(retailer,sku_id)
        WHERE NOT coalesce(p.es_marketplace,false) AND p.selling_price > 0
        GROUP BY 1,2,3
    ),
    m AS (SELECT trade_item_id, retailer, median(pr) p FROM d GROUP BY 1,2 HAVING count(DISTINCT dt) >= 4),
    g AS (SELECT trade_item_id, count(*) n_tiendas, min(p) pmin, max(p) pmax, max(p)/min(p) ratio FROM m GROUP BY 1 HAVING count(*) >= 2 AND max(p)/min(p) > 2.0)
    SELECT g.trade_item_id, ti.brand, ti.commercial_description, g.n_tiendas, round(g.pmin,2) pmin, round(g.pmax,2) pmax, round(g.ratio,2) ratio,
           list(m.retailer || ':' || round(m.p,2)::varchar || '(' || b.match_method || ')' ORDER BY m.p) detalle
    FROM g JOIN dim_trade_item ti USING(trade_item_id) JOIN m USING(trade_item_id)
    JOIN (
        SELECT trade_item_id, retailer, string_agg(DISTINCT match_method, ',' ORDER BY match_method) AS match_method
        FROM bridge_sku_trade_item GROUP BY 1, 2
    ) b USING(trade_item_id, retailer)
    GROUP BY g.trade_item_id, ti.brand, ti.commercial_description, g.n_tiendas, g.pmin, g.pmax, g.ratio
    ORDER BY g.ratio DESC
""")
cifra("outliers_ratio2_n", len(outliers))
outliers

# %% [markdown]
# ## §3. Impacto de tarjetas de fidelización y promociones (`list_price` vs `selling_price` vs `card_price`)

# %%
# Mapeo homologado de departamentos (51 pares exactos verificados)
MAPEO_DEPTO = {
    ("metro", "Abarrotes"): "Abarrotes y Desayuno",
    ("metro", "Desayuno"): "Abarrotes y Desayuno",
    ("metro", "Lácteos"): "Lácteos, Quesos y Fiambres",
    ("metro", "Embutidos y Fiambres"): "Lácteos, Quesos y Fiambres",
    ("metro", "Carnes, Aves y Pescados"): "Carnes, Frutas y Frescos",
    ("metro", "Frutas y Verduras"): "Carnes, Frutas y Frescos",
    ("metro", "Panadería y Pastelería"): "Panadería y Comidas",
    ("metro", "Comidas y Rostizados"): "Panadería y Comidas",
    ("metro", "Congelados"): "Congelados",
    ("metro", "Aguas y Bebidas"): "Bebidas sin Alcohol",
    ("metro", "Cervezas, Vinos y Licores"): "Vinos, Cervezas y Licores",
    ("metro", "Limpieza"): "Limpieza",
    ("metro", "Higiene, Salud y Belleza"): "Cuidado Personal y Bebé",
    ("metro", "Mascotas"): "Mascotas",
    ("plazavea", "Abarrotes"): "Abarrotes y Desayuno",
    ("plazavea", "Desayunos"): "Abarrotes y Desayuno",
    ("plazavea", "Packs"): "Packs / Otros",
    ("plazavea", "Lácteos y Huevos"): "Lácteos, Quesos y Fiambres",
    ("plazavea", "Quesos y Fiambres"): "Lácteos, Quesos y Fiambres",
    ("plazavea", "Carnes, Aves y Pescados"): "Carnes, Frutas y Frescos",
    ("plazavea", "Frutas y Verduras"): "Carnes, Frutas y Frescos",
    ("plazavea", "Panadería y Pastelería"): "Panadería y Comidas",
    ("plazavea", "Pollo Rostizado y Comidas Preparadas"): "Panadería y Comidas",
    ("plazavea", "Congelados"): "Congelados",
    ("plazavea", "Bebidas"): "Bebidas sin Alcohol",
    ("plazavea", "Vinos, licores y cervezas"): "Vinos, Cervezas y Licores",
    ("plazavea", "Limpieza"): "Limpieza",
    ("plazavea", "Cuidado Personal y Salud"): "Cuidado Personal y Bebé",
    ("plazavea", "Bebé e Infantil"): "Cuidado Personal y Bebé",
    ("plazavea", "Mascotas"): "Mascotas",
    ("tottus", "Alimentos y bebidas"): "Alimentos y Bebidas (sin desagregar)",
    ("tottus", "Útiles de aseo y limpieza"): "Limpieza",
    ("tottus", "Belleza, higiene y salud"): "Cuidado Personal y Bebé",
    ("tottus", "Mascotas"): "Mascotas",
    ("wong", "Abarrotes"): "Abarrotes y Desayuno",
    ("wong", "Desayuno"): "Abarrotes y Desayuno",
    ("wong", "Lácteos"): "Lácteos, Quesos y Fiambres",
    ("wong", "Embutidos y Fiambres"): "Lácteos, Quesos y Fiambres",
    ("wong", "Carnes, Aves y Pescados"): "Carnes, Frutas y Frescos",
    ("wong", "Frutas y Verduras"): "Carnes, Frutas y Frescos",
    ("wong", "Panadería y Pastelería"): "Panadería y Comidas",
    ("wong", "Comidas y Rostizados"): "Panadería y Comidas",
    ("wong", "Congelados"): "Congelados",
    ("wong", "Aguas y Bebidas"): "Bebidas sin Alcohol",
    ("wong", "Cervezas, Vinos y Licores"): "Vinos, Cervezas y Licores",
    ("wong", "Limpieza"): "Limpieza",
    ("wong", "Higiene, Salud y Belleza"): "Cuidado Personal y Bebé",
    ("wong", "Niños y Bebés"): "Cuidado Personal y Bebé",
    ("wong", "Mascotas"): "Mascotas",
    ("wong", "Navidad"): "Packs / Otros",
    ("wong", "Electrohogar"): "Packs / Otros",
}

p_ult = sql("""
    SELECT retailer, sku_id, departamento, list_price, selling_price, card_price, card_program,
           len(promociones) AS n_promos
    FROM precios WHERE dt = $ult AND NOT coalesce(es_marketplace, false) AND selling_price > 0
""", ult=ULT)
p_ult["depto_hom"] = [MAPEO_DEPTO.get((r, d), "Otros") for r, d in zip(p_ult.retailer, p_ult.departamento)]
p_ult["tiene_desc"] = p_ult.list_price.notna() & (p_ult.list_price > p_ult.selling_price + 0.005)
p_ult["desc_pct"] = np.where(p_ult.tiene_desc & (p_ult.list_price > 0), (1 - p_ult.selling_price / p_ult.list_price) * 100, np.nan)
p_ult["tiene_tarjeta"] = p_ult.card_price.notna() & (p_ult.card_price > 0) & (p_ult.card_price < p_ult.selling_price - 0.005)
p_ult["ahorro_tarj_vs_list_pct"] = np.where(p_ult.tiene_tarjeta & (p_ult.list_price > 0), (1 - p_ult.card_price / p_ult.list_price) * 100, np.nan)
p_ult["ahorro_tarj_extra_pct"] = np.where(p_ult.tiene_tarjeta, (1 - p_ult.card_price / p_ult.selling_price) * 100, np.nan)

res_promo = p_ult.groupby("retailer").agg(
    skus=("sku_id", "count"),
    pct_desc=("tiene_desc", "mean"),
    desc_med=("desc_pct", "median"),
    desc_iqr=("desc_pct", lambda s: s.quantile(0.75) - s.quantile(0.25)),
    pct_promo_tag=("n_promos", lambda s: (s > 0).mean()),
    n_tarj=("tiene_tarjeta", "sum"),
    pct_tarj=("tiene_tarjeta", "mean"),
    tarj_extra_med=("ahorro_tarj_extra_pct", "median"),
).loc[CADENAS]
for r in CADENAS:
    cifra(f"ult_pct_desc_{r}", res_promo.loc[r, "pct_desc"])
    cifra(f"ult_desc_med_{r}", res_promo.loc[r, "desc_med"], 1)
    cifra(f"ult_n_tarj_{r}", int(res_promo.loc[r, "n_tarj"]))
    cifra(f"ult_tarj_extra_med_{r}", res_promo.loc[r, "tarj_extra_med"], 1)

# Chi-cuadrado + V de Cramér en catálogo (descriptivo) y Kruskal-Wallis en profundidad
ct_desc = pd.crosstab(p_ult.retailer, p_ult.tiene_desc)
chi2_d, p_chi2_d, _, _ = stats.chi2_contingency(ct_desc, correction=False)
v_cramer_d = stats.contingency.association(ct_desc, method="cramer")
grupos_prof = [p_ult.loc[(p_ult.retailer == r) & p_ult.tiene_desc, "desc_pct"].to_numpy() for r in CADENAS]
kw_h, kw_p = stats.kruskal(*grupos_prof)
eps2 = kw_h / (sum(len(g) for g in grupos_prof) - 1)
cifra("desc_cramer_v", v_cramer_d, 3); cifra("desc_kw_h", kw_h, 1); cifra("desc_kw_eps2", eps2, 4)

# Cochran Q + McNemar sobre B4 el 25-nov (controla surtido)
from statsmodels.stats.contingency_tables import cochrans_q, mcnemar
b4_desc = sql("""
    SELECT b.trade_item_id, p.retailer, max(CASE WHEN p.list_price > p.selling_price + 0.005 THEN 1 ELSE 0 END) AS disc
    FROM precios p JOIN bridge_sku_trade_item b USING (retailer, sku_id)
    WHERE p.dt = $ult AND NOT coalesce(p.es_marketplace, false) AND p.selling_price > 0
    GROUP BY ALL
""", ult=ULT).pivot(index="trade_item_id", columns="retailer", values="disc")[CADENAS].dropna()
cq = cochrans_q(b4_desc.to_numpy())
cifra("b4_cochran_q", float(cq.statistic), 2); cifra("b4_cochran_p", float(cq.pvalue), 6)
print(f"Catálogo ({ULT}): Cramér V={v_cramer_d:.3f} | Profundidad KW H={kw_h:.1f}, ε²={eps2:.4f} | B4 Cochran Q={cq.statistic:.2f} (p={cq.pvalue:.2e})")
res_promo.style.format({"pct_desc": "{:.1%}", "pct_promo_tag": "{:.1%}", "pct_tarj": "{:.2%}", "desc_med": "{:.1f}%", "tarj_extra_med": "{:.1f}%"})

# %%
# Liderazgo en B4 el 25-nov bajo 3 regímenes de precio: lista, venta abierta y efectivo (min(venta, tarjeta))
b4_3reg = sql("""
    SELECT b.trade_item_id, p.retailer,
           min(CASE WHEN p.list_price > 0 THEN p.list_price END) AS p_lista,
           min(p.selling_price) AS p_venta,
           min(CASE WHEN p.card_price > 0 THEN least(p.selling_price, p.card_price) ELSE p.selling_price END) AS p_efectivo
    FROM precios p JOIN bridge_sku_trade_item b USING (retailer, sku_id)
    WHERE p.dt = $ult AND NOT coalesce(p.es_marketplace, false) AND p.selling_price > 0
    GROUP BY ALL
""", ult=ULT)
pivs = {reg: b4_3reg.pivot(index="trade_item_id", columns="retailer", values=reg).reindex(columns=CADENAS).dropna()
        for reg in ["p_lista", "p_venta", "p_efectivo"]}
reg_etq = {"p_lista": "Precio lista", "p_venta": "Venta abierta", "p_efectivo": "Con tarjeta"}
reg_slug = {"p_lista": "lista", "p_venta": "venta", "p_efectivo": "efectivo"}
lid = []
for reg, df_r in pivs.items():
    mmin = df_r.min(axis=1)
    for r in CADENAS:
        lid.append({"reg_key": reg_slug[reg], "regimen": reg_etq[reg], "cadena": ETQ[r], "retailer": r,
                    "pct_mas_barato": (df_r[r] <= mmin + 1e-6).mean() * 100,
                    "costo_canasta": df_r[r].sum()})
lid_df = pd.DataFrame(lid)
for _, row in lid_df.iterrows():
    cifra(f"lid_{row.reg_key}_{row.retailer}", row.pct_mas_barato, 1)

fig, axes = plt.subplots(1, 2, figsize=(13.5, 5.0), layout="constrained")
piv_lid = lid_df.pivot(index="regimen", columns="cadena", values="pct_mas_barato").loc[list(reg_etq.values()), [ETQ[r] for r in CADENAS]]
piv_lid.plot(kind="bar", color=[COLOR[r] for r in CADENAS], ax=axes[0], width=0.75)
axes[0].set(title=f"¿Quién tiene el precio más bajo en B4? (n={len(pivs['p_venta'])}, {ULT})", ylabel="% productos empatado o líder", xlabel=None, ylim=(0, 95))
axes[0].tick_params(axis="x", rotation=0)
axes[0].legend(title=None, ncol=4, loc="upper center", frameon=False, fontsize=9)
for c in axes[0].containers:
    axes[0].bar_label(c, fmt="%.0f%%", fontsize=8, padding=2)

# Panel B: frecuencia de descuento por departamento homologado
depto_res = p_ult.groupby(["depto_hom", "retailer"], as_index=False).agg(pct=("tiene_desc", "mean"), n=("sku_id", "count"))
piv_dep = depto_res.pivot(index="depto_hom", columns="retailer", values="pct").reindex(columns=CADENAS) * 100
piv_dep = piv_dep.sort_values("plazavea", ascending=True)
sns.heatmap(piv_dep, annot=True, fmt=".0f", cmap="YlOrRd", vmin=0, vmax=80, linewidths=0.6, ax=axes[1],
            xticklabels=[ETQ[r] for r in CADENAS], cbar_kws={"label": "% SKUs con descuento"})
axes[1].set(title="Incidencia de descuento (%) por departamento homologado", xlabel=None, ylabel=None)
lid_pv_v = lid_df.query("reg_key == 'venta' and retailer == 'plazavea'")["pct_mas_barato"].iloc[0]
lid_tot_e = lid_df.query("reg_key == 'efectivo' and retailer == 'tottus'")["pct_mas_barato"].iloc[0]
fig.suptitle(f"Fig. 3 — En B4 ({ULT}), Plaza Vea lidera en el {lid_pv_v:.0f} % de productos; Tottus alcanza {lid_tot_e:.0f} % con tarjeta", fontweight="bold", x=0.01, ha="left")
guardar_fig(fig, "fig03_descuentos_y_tarjetas")
lid_df.pivot(index="regimen", columns="cadena", values="costo_canasta").round(2)

# %% [markdown]
# ## §4. Canasta básica sin marca (`equivalentes`) y Marca Propia vs. Marca Líder

# %%
# Snapshot más reciente (2026-11-25) agregado determinísticamente a (group_code, retailer, trade_item_id) para evitar doble conteo por SKU
eq_raw = sql("""
    SELECT * FROM equivalentes WHERE dt = $ult
    ORDER BY group_code, retailer, precio_por_unidad_base ASC, trade_item_id, sku_id
""", ult=ULT)
eq = eq_raw.drop_duplicates(["group_code", "retailer", "trade_item_id"]).copy()

# Resumen por macro-categoría y unidad de comparación (NUNCA promediar entre unidades distintas)
grp_stats = (
    eq.groupby(["category_id", "comparison_unit", "group_code", "group_description"], as_index=False)
    .agg(min_u=("precio_por_unidad_base", "min"),
         med_u=("precio_por_unidad_base", "median"),
         max_u=("precio_por_unidad_base", "max"),
         n_ti=("trade_item_id", "nunique"),
         n_tiendas=("n_tiendas_grupo", "first"))
)
grp_stats["ahorro_vs_med_pct"] = (1 - grp_stats["min_u"] / grp_stats["med_u"]) * 100
macro_res = (
    grp_stats[grp_stats.n_ti >= 3]
    .groupby(["category_id", "comparison_unit"], as_index=False)
    .agg(grupos=("group_code", "count"),
         ahorro_med_pct=("ahorro_vs_med_pct", "median"),
         ahorro_iqr=("ahorro_vs_med_pct", lambda s: s.quantile(0.75) - s.quantile(0.25)),
         med_precio_u=("med_u", "median"),
         min_precio_u=("min_u", "median"))
    .sort_values("ahorro_med_pct", ascending=False)
)
cifra("eq_ahorro_global_med_pct", grp_stats.loc[grp_stats.n_ti >= 3, "ahorro_vs_med_pct"].median(), 1)
display(macro_res.round(2))

# Liderazgo por tienda en grupos con >=3 cadenas presentes (25-nov)
eq_3t = eq[eq.n_tiendas_grupo >= 3].copy()
eq_lead = (
    eq_3t.groupby(["retailer", "group_code"], as_index=False)
    .agg(es_mas_barato=("rank_barato_en_grupo", lambda s: int((s == 1).any())),
         brecha_min=("brecha_vs_barato_pct", "min"))
    .groupby("retailer", as_index=False)
    .agg(grupos=("group_code", "count"),
         pct_tiene_barato=("es_mas_barato", lambda s: s.mean() * 100),
         brecha_med_pct=("brecha_min", "median"))
    .set_index("retailer").loc[CADENAS]
)
for r in CADENAS:
    cifra(f"eq_pct_barato_{r}", eq_lead.loc[r, "pct_tiene_barato"], 1)
    cifra(f"eq_brecha_med_{r}", eq_lead.loc[r, "brecha_med_pct"], 1)
eq_lead.round(2)

# %%
# Marca propia vs. marca líder nacional dentro de la MISMA cadena y mismo group_code
MP_POR_CADENA = {
    "plazavea": {"bells", "bellsfrescos", "bellsseleccion"},
    "metro": {"cuisineco", "metro", "maxima"},
    "wong": {"cuisineco", "wong"},
    "tottus": {"tottus", "preciouno", "tottusxplend"},
}
TODAS_MP = set().union(*MP_POR_CADENA.values())

eq["es_mp_propia"] = [m in MP_POR_CADENA.get(r, set()) for r, m in zip(eq.retailer, eq.marca_norm.fillna(""))]
eq["es_mp_alguna"] = eq.marca_norm.fillna("").isin(TODAS_MP)

# Definición de marca líder nacional por group_code (fijada el 25-nov):
# marca no propia presente en más tiendas; desempate por más trade items, luego mayor mediana de precio/unidad
nac = eq[~eq.es_mp_alguna & eq.marca_norm.notna()]
cand_lider = (
    nac.groupby(["group_code", "marca_norm"], as_index=False)
    .agg(n_tiendas=("retailer", "nunique"), n_ti=("trade_item_id", "nunique"), med_p=("precio_por_unidad_base", "median"))
    .sort_values(["group_code", "n_tiendas", "n_ti", "med_p"], ascending=[True, False, False, False])
)
lider_por_grupo = cand_lider.drop_duplicates("group_code").set_index("group_code")["marca_norm"].to_dict()
eq["es_lider"] = [m == lider_por_grupo.get(g) for g, m in zip(eq.group_code, eq.marca_norm.fillna(""))]

mp_min = eq[eq.es_mp_propia].sort_values(["precio_por_unidad_base", "trade_item_id", "sku_id"], kind="mergesort").drop_duplicates(["group_code", "retailer"])
lid_min = eq[eq.es_lider].sort_values(["precio_por_unidad_base", "trade_item_id", "sku_id"], kind="mergesort").drop_duplicates(["group_code", "retailer"])
pares_mp = mp_min.merge(
    lid_min, on=["group_code", "retailer", "category_id", "comparison_unit"], suffixes=("_mp", "_lid")
)
pares_mp["ahorro_pct"] = (1 - pares_mp.precio_por_unidad_base_mp / pares_mp.precio_por_unidad_base_lid) * 100
pares_mp["log_ratio"] = np.log(pares_mp.precio_por_unidad_base_mp / pares_mp.precio_por_unidad_base_lid)

# Pruebas pareadas por cadena + Holm (con guarda para NaN)
mp_res = []
for r in CADENAS:
    sub = pares_mp[pares_mp.retailer == r]
    med, lo, hi = boot_ci(sub.ahorro_pct, np.median)
    w_p = float(stats.wilcoxon(sub.log_ratio, zero_method="pratt", method="approx").pvalue) if len(sub) >= 5 else np.nan
    mp_res.append({"retailer": r, "cadena": ETQ[r], "n_pares": len(sub), "ahorro_med_pct": med, "ic_lo": lo, "ic_hi": hi,
                   "pct_mp_mas_barata": (sub.ahorro_pct > 0).mean() * 100, "p_wilcoxon": w_p})
mp_df = pd.DataFrame(mp_res)
valid_p = mp_df["p_wilcoxon"].notna()
mp_df["p_holm"] = np.nan
if valid_p.any():
    mp_df.loc[valid_p, "p_holm"] = multipletests(mp_df.loc[valid_p, "p_wilcoxon"], method="holm")[1]

# Pooled bootstrap por cluster (group_code)
grps_u = pares_mp.group_code.unique()
boot_pool = []
for _ in range(N_BOOT):
    muestra = RNG.choice(grps_u, size=len(grps_u), replace=True)
    # conteo de ocurrencias por grupo para ponderar rápido
    pesos = pd.Series(muestra).value_counts()
    sub_v = pares_mp.merge(pesos.rename("w"), left_on="group_code", right_index=True)
    boot_pool.append(np.median(np.repeat(sub_v.ahorro_pct.to_numpy(), sub_v.w.to_numpy())))
pool_med = float(pares_mp.ahorro_pct.median())
pool_lo, pool_hi = float(np.quantile(boot_pool, 0.025)), float(np.quantile(boot_pool, 0.975))

# Sensibilidad controlando tamaño de envase (±25 %, misma unidad base)
pares_tam = pares_mp[
    pares_mp.contenido_total_mp.notna() & pares_mp.contenido_total_lid.notna() & (pares_mp.contenido_total_lid > 0)
    & (pares_mp.contenido_unidad_base_mp == pares_mp.contenido_unidad_base_lid)
    & (np.abs(pares_mp.contenido_total_mp / pares_mp.contenido_total_lid - 1) <= 0.25)
]
cifra("mp_n_pares_total", len(pares_mp)); cifra("mp_n_grupos", len(grps_u))
cifra("mp_ahorro_pool_med", pool_med, 1); cifra("mp_ahorro_pool_lo", pool_lo, 1); cifra("mp_ahorro_pool_hi", pool_hi, 1)
cifra("mp_ahorro_tam25_med", pares_tam.ahorro_pct.median(), 1); cifra("mp_n_pares_tam25", len(pares_tam))
for _, row in mp_df.iterrows():
    cifra(f"mp_ahorro_{row.retailer}", row.ahorro_med_pct, 1)
    cifra(f"mp_n_{row.retailer}", int(row.n_pares))
print(f"Ahorro MP vs líder (pooled cluster-boot): {pool_med:.1f}% [IC95%: {pool_lo:.1f}%, {pool_hi:.1f}%], n={len(pares_mp)} pares ({len(grps_u)} grupos)")
print(f"Sensibilidad tamaño ±25%: {pares_tam.ahorro_pct.median():.1f}% (n={len(pares_tam)} pares)")

# Escalera por submarca propia
submarca_df = (
    pares_mp.groupby(["retailer", "marca_norm_mp"], as_index=False)
    .agg(n=("ahorro_pct", "count"), ahorro_med=("ahorro_pct", "median"), p25=("ahorro_pct", lambda s: s.quantile(0.25)), p75=("ahorro_pct", lambda s: s.quantile(0.75)))
    .query("n >= 5").sort_values("ahorro_med", ascending=False)
)
display(mp_df.round(3))
submarca_df.round(1)

# %%
# Fig. 4 Seaborn: izquierda ahorro MP vs líder por cadena y escalera de submarcas; derecha ahorro sin marca por macro-categoría
fig, axes = plt.subplots(1, 2, figsize=(13.5, 5.2), layout="constrained")
ax = axes[0]
orden_sub = submarca_df.marca_norm_mp.tolist()
p_plot = pares_mp[pares_mp.marca_norm_mp.isin(orden_sub)].copy()
p_plot["etq_sub"] = p_plot["marca_norm_mp"] + " (" + p_plot["retailer"].map(ETQ) + ")"
orden_etq = [f"{r.marca_norm_mp} ({ETQ[r.retailer]})" for _, r in submarca_df.iterrows()]
pal_sub = {f"{r.marca_norm_mp} ({ETQ[r.retailer]})": COLOR[r.retailer] for _, r in submarca_df.iterrows()}
sns.boxplot(data=p_plot, y="etq_sub", x="ahorro_pct", order=orden_etq, hue="etq_sub", palette=pal_sub, legend=False, showfliers=False, width=0.55, ax=ax)
sns.stripplot(data=p_plot, y="etq_sub", x="ahorro_pct", order=orden_etq, color="0.2", alpha=0.35, size=3, jitter=0.18, ax=ax)
ax.axvline(0, color="0.3", ls="--", lw=1)
ax.set(title=f"Ahorro de marca propia vs. líder nacional (n={len(pares_mp)} pares)", xlabel="Ahorro porcentual vs. líder (%)", ylabel=None, xlim=(-60, 80))

ax = axes[1]
g_plot = grp_stats[grp_stats.n_ti >= 3].copy()
ord_cat = g_plot.groupby("category_id")["ahorro_vs_med_pct"].median().sort_values(ascending=False).index.tolist()
sns.boxplot(data=g_plot, y="category_id", x="ahorro_vs_med_pct", order=ord_cat, color="#4C72B0", showfliers=False, width=0.55, ax=ax)
sns.stripplot(data=g_plot, y="category_id", x="ahorro_vs_med_pct", order=ord_cat, color="0.2", alpha=0.4, size=3.5, jitter=0.18, ax=ax)
ax.set(title="Ahorro del producto más barato vs. mediana del grupo", xlabel="Ahorro frente a mediana del grupo (%)", ylabel=None, xlim=(0, 85))
fig.suptitle("Fig. 4 — Marca propia ahorra 16.2 % frente al líder nacional; la dispersión intragrupo supera el 32 %", fontweight="bold", x=0.01, ha="left")
guardar_fig(fig, "fig04_marca_propia_y_equivalentes")

# %% [markdown]
# ## §5. Dinámica temporal (15–27 de noviembre, capturas balanceadas)
#
# Entre capturas consecutivas hay huecos de 1, 2 y 3 días (`18→21` nov: 3 días; `22→24` nov: 2 días).
# Para comparar tasas de cambio sin sesgo por longitud del intervalo, ajustamos un GLM binomial con
# enlace `cloglog` y `offset = log(gap_dias)`, de donde el *hazard* diario es $h = 1 - \exp(-\exp(\eta))$.

# %%
ts = sql("""
    SELECT dt, retailer, sku_id, list_price, selling_price, card_price
    FROM precios WHERE NOT coalesce(es_marketplace, false) AND selling_price > 0
    ORDER BY retailer, sku_id, dt
""")
ts["dt"] = pd.to_datetime(ts["dt"])

# Panel balanceado (SKUs presentes en todas las capturas)
n_dias_sku = ts.groupby(["retailer", "sku_id"])["dt"].nunique()
bal_idx = n_dias_sku[n_dias_sku == len(FECHAS)].index
ts_bal = ts.set_index(["retailer", "sku_id"]).loc[bal_idx].reset_index().sort_values(["retailer", "sku_id", "dt"])
n_bal = ts_bal.groupby("retailer")["sku_id"].nunique().loc[CADENAS]
for r in CADENAS:
    cifra(f"bal_skus_{r}", int(n_bal[r]))

# Transiciones consecutivas en el panel balanceado
ts_bal["prev_dt"] = ts_bal.groupby(["retailer", "sku_id"])["dt"].shift(1)
ts_bal["prev_sell"] = ts_bal.groupby(["retailer", "sku_id"])["selling_price"].shift(1)
ts_bal["prev_list"] = ts_bal.groupby(["retailer", "sku_id"])["list_price"].shift(1)
tr = ts_bal[ts_bal.prev_dt.notna()].copy()
tr["gap"] = (tr.dt - tr.prev_dt).dt.days
tr["chg_sell"] = (np.abs(tr.selling_price - tr.prev_sell) > 0.005).astype(int)
tr["chg_list"] = np.where(tr.list_price.notna() & tr.prev_list.notna(), (np.abs(tr.list_price - tr.prev_list) > 0.005).astype(float), np.nan)
tr["dir_sell"] = np.sign(np.round(tr.selling_price - tr.prev_sell, 2))

# Tasa diaria ajustada (GLM cloglog + offset log(gap), SE cluster por sku_id)
def hazard_diario(col_chg: str) -> pd.DataFrame:
    sub = tr[tr[col_chg].notna()].copy()
    mod = smf.glm(
        f"{col_chg} ~ 0 + C(retailer)", data=sub,
        family=sm.families.Binomial(link=sm.families.links.CLogLog()),
        offset=np.log(sub["gap"].to_numpy()),
    ).fit(cov_type="cluster", cov_kwds={"groups": sub["retailer"] + "|" + sub["sku_id"]})
    out = []
    for r in CADENAS:
        eta = mod.params[f"C(retailer)[{r}]"]
        se = mod.bse[f"C(retailer)[{r}]"]
        h = lambda z: (1 - np.exp(-np.exp(z))) * 100
        out.append({"retailer": r, "hazard_diario_pct": h(eta), "ic_lo": h(eta - 1.96 * se), "ic_hi": h(eta + 1.96 * se)})
    return pd.DataFrame(out).set_index("retailer")


haz_sell = hazard_diario("chg_sell")
haz_list = hazard_diario("chg_list")

# Asimetría subidas vs bajadas a nivel de SKU (cambio neto primer vs último día)
ext = ts_bal[ts_bal.dt.isin([pd.Timestamp(FECHAS[0]), pd.Timestamp(ULT)])].pivot(index=["retailer", "sku_id"], columns="dt", values="selling_price")
ext["neto"] = np.round(ext[pd.Timestamp(ULT)] - ext[pd.Timestamp(FECHAS[0])], 2)
ext["pct_neto"] = (ext[pd.Timestamp(ULT)] / ext[pd.Timestamp(FECHAS[0])] - 1) * 100
ext = ext.reset_index()

din_rows = []
for r in CADENAS:
    sub = ext[ext.retailer == r]
    n_sube = int((sub.neto > 0).sum())
    n_baja = int((sub.neto < 0).sum())
    n_eq = int((sub.neto == 0).sum())
    p_bin = stats.binomtest(n_sube, n_sube + n_baja, 0.5).pvalue if (n_sube + n_baja) > 0 else 1.0
    # Índice de Jevons acumulado (15 -> 25 nov) con IC bootstrap sobre SKUs
    d_log = np.log(sub[pd.Timestamp(ULT)] / sub[pd.Timestamp(FECHAS[0])]).to_numpy()
    j_est, j_lo, j_hi = _boot_bca(d_log, np.mean)
    din_rows.append({
        "retailer": r, "cadena": ETQ[r], "skus_bal": len(sub),
        "hazard_sell_dia": haz_sell.loc[r, "hazard_diario_pct"],
        "hazard_list_dia": haz_list.loc[r, "hazard_diario_pct"],
        "pct_sube_neto": n_sube / len(sub) * 100, "pct_baja_neto": n_baja / len(sub) * 100,
        "pct_igual": n_eq / len(sub) * 100,
        "jevons_acum_pct": np.expm1(j_est) * 100, "j_lo": np.expm1(j_lo) * 100, "j_hi": np.expm1(j_hi) * 100,
        "p_binom": float(p_bin),
    })
din_df = pd.DataFrame(din_rows)
din_df["p_holm"] = multipletests(din_df["p_binom"], method="holm")[1]
for _, row in din_df.iterrows():
    cifra(f"din_haz_sell_{row.retailer}", row.hazard_sell_dia, 2)
    cifra(f"din_haz_list_{row.retailer}", row.hazard_list_dia, 2)
    cifra(f"din_jevons_{row.retailer}", row.jevons_acum_pct, 2)
    cifra(f"din_pholm_{row.retailer}", row.p_holm, 6)

# Serie diaria del índice de Jevons (base 2026-11-15 = 100)
base_15 = ts_bal[ts_bal.dt == pd.Timestamp(FECHAS[0])].set_index(["retailer", "sku_id"])["selling_price"]
ts_bal["jev_log"] = np.log(ts_bal["selling_price"]) - np.log(ts_bal.set_index(["retailer", "sku_id"]).index.map(base_15).to_numpy())
jev_serie = ts_bal.groupby(["dt", "retailer"], as_index=False)["jev_log"].mean()
jev_serie["indice"] = np.exp(jev_serie["jev_log"]) * 100

fig, axes = plt.subplots(1, 2, figsize=(13, 4.6), layout="constrained")
ax = axes[0]
for r in CADENAS:
    d = jev_serie[jev_serie.retailer == r]
    ax.plot(d.dt, d.indice, marker="o", lw=2, color=COLOR[r], label=ETQ[r])
    ax.annotate(f"{ETQ[r]} ({d.indice.iloc[-1]:.2f})", (d.dt.iloc[-1], d.indice.iloc[-1]),
                xytext=(5, 0), textcoords="offset points", color=COLOR[r], fontweight="bold", va="center", fontsize=9)
ax.axhline(100, color="0.4", ls="--", lw=1)
ax.set(title="Índice de precios Jevons (panel balanceado, 15 nov = 100)", ylabel="Índice (15 nov = 100)", xlabel=None,
       xlim=(pd.Timestamp(FECHAS[0]) - pd.Timedelta(hours=12), pd.Timestamp(ULT) + pd.Timedelta(days=2.2)))
ax.set_xticks(pd.to_datetime([str(d) for d in FECHAS]))
ax.set_xticklabels([d.strftime("%d/%m") for d in pd.to_datetime([str(d) for d in FECHAS])])

ax = axes[1]
x = np.arange(len(CADENAS)); w = 0.36
ax.bar(x - w / 2, din_df.hazard_sell_dia, w, color=[COLOR[r] for r in CADENAS], label="Precio venta (color cadena)")
ax.bar(x + w / 2, din_df.hazard_list_dia, w, color="0.72", label="Precio lista (gris)")
ax.set_xticks(x, [ETQ[r] for r in CADENAS])
ax.set(title="Tasa diaria de cambio de precio (hazard GLM cloglog)", ylabel="% SKUs que cambian por día", xlabel=None, ylim=(0, 8))
for c in ax.containers:
    ax.bar_label(c, fmt="%.1f%%", fontsize=8, padding=2)
ax.legend()
tot_haz = din_df.set_index("retailer").loc["tottus", "hazard_sell_dia"]
pv_jev = din_df.set_index("retailer").loc["plazavea", "jevons_acum_pct"]
fig.suptitle(f"Fig. 5 — Tottus rota más precios ({tot_haz:.1f} %/día), Plaza Vea lidera la caída neta ({pv_jev:+.2f} %)", fontweight="bold", x=0.01, ha="left")
guardar_fig(fig, "fig05_dinamica_temporal")
din_df.round(3)

# %% [markdown]
# ## §6. Nuevas capas post-v0.1.8: Canasta INEI, multicombo y corte Black Friday
#
# 1. **Canasta Básica Ponderada INEI (`scripts/analisis/canasta_ponderada.py`):** costo mensual ponderado (S/) entre marcas líderes y marcas propias por cadena en `equivalentes` el último día (`2026-11-27`).
# 2. **Promociones multicombo (`scripts/matching/promociones.py`):** incidencia en canal propio y reducción porcentual efectiva en `2x1`, `3x2`, `2do al X%` (incl. `Tag-p2con40`) y combos de precio fijo (incl. `Tag-p2x23.90`).
# 3. **Corte Black Friday (`campana_bf_resumen` + `auditoria_ofertas_30d`):** comparación Pre-Black Friday (`15–26 nov`) vs. Black Friday (`27 nov`) en incidencia/profundidad de descuentos, índice Jevons y detección de saltos de `list_price > 15 %` en 7 días. *(Nota: la regla de mediana 30d exige `n_obs_30d >= 10` capturas previas; con 10 fechas totales, el máximo observado es `n_obs_30d = 9`, por lo que esa regla aún requiere más días de historia).*

# %%
# 6.1 Canasta Básica Ponderada INEI (2026-11-27)
inei_df = pd.DataFrame(comparar_canasta_lider_vs_propia(con, dt=ULT)).set_index("retailer").reindex(CADENAS)
for r in CADENAS:
    cifra(f"inei_tipos_{r}", int(inei_df.loc[r, "n_tipos_comparados"]))
    cifra(f"inei_lider_{r}", float(inei_df.loc[r, "costo_lider"]), 2)
    cifra(f"inei_propia_{r}", float(inei_df.loc[r, "costo_propia"]), 2)
    cifra(f"inei_ahorro_{r}", float(inei_df.loc[r, "ahorro_pct"]), 2)
display(inei_df)

# %%
# 6.2 Promociones multicombo en canal propio (2026-11-27)
promo_raw = sql("""
    SELECT retailer, sku_id, selling_price, promociones
    FROM precios
    WHERE dt = $ult
      AND NOT coalesce(es_marketplace, false)
      AND selling_price > 0
""", ult=ULT)

mc_rows = []
for row in promo_raw.itertuples(index=False):
    promos = row.promociones
    if promos is None or len(promos) == 0:
        continue
    best = None
    for p_txt in promos:
        parsed = parse_promocion_texto(str(p_txt), float(row.selling_price))
        if parsed is not None and (best is None or parsed.precio_unitario_efectivo < best.precio_unitario_efectivo):
            best = parsed
    if best is not None:
        ahorro_eff = (1.0 - best.precio_unitario_efectivo / float(row.selling_price)) * 100.0
        fam = "2do_al_X" if best.tipo_promo.startswith("2do_al_") else best.tipo_promo
        mc_rows.append({
            "retailer": row.retailer,
            "sku_id": row.sku_id,
            "tipo_promo": best.tipo_promo,
            "familia": fam,
            "unidades": best.unidades,
            "ahorro_eff_pct": ahorro_eff,
        })

mc_df = pd.DataFrame(mc_rows)
tot_skus_ult = promo_raw.groupby("retailer")["sku_id"].nunique().reindex(CADENAS)
mc_res = mc_df.groupby("retailer").agg(
    skus_mc=("sku_id", "nunique"),
    ahorro_eff_med=("ahorro_eff_pct", "median"),
    ahorro_eff_p25=("ahorro_eff_pct", lambda s: np.percentile(s, 25)),
    ahorro_eff_p75=("ahorro_eff_pct", lambda s: np.percentile(s, 75)),
).reindex(CADENAS).fillna(0.0)
mc_res["skus_propio"] = tot_skus_ult
mc_res["pct_mc"] = mc_res["skus_mc"] / mc_res["skus_propio"] * 100.0

cifra("promo_mc_total_skus", int(mc_res["skus_mc"].sum()))
for r in CADENAS:
    cifra(f"promo_mc_skus_{r}", int(mc_res.loc[r, "skus_mc"]))
    cifra(f"promo_mc_pct_{r}", float(mc_res.loc[r, "pct_mc"]), 2)
    cifra(f"promo_mc_ahorro_med_{r}", float(mc_res.loc[r, "ahorro_eff_med"]), 2)

mc_fam = mc_df.groupby("familia", as_index=False).agg(
    skus=("sku_id", "count"),
    ahorro_med=("ahorro_eff_pct", "median"),
).sort_values("skus", ascending=False)
for _, frow in mc_fam.iterrows():
    slug = str(frow.familia).lower()
    cifra(f"promo_fam_skus_{slug}", int(frow.skus))
    cifra(f"promo_fam_ahorro_{slug}", float(frow.ahorro_med), 2)
display(mc_res.round(2))
display(mc_fam.round(2))

# %%
# 6.3 Corte Black Friday (`PRE_BF` 15-26 nov vs `BLACK_FRIDAY` 27 nov) y auditoría 30d/7d
bf_df = sql("""
    SELECT retailer, fase_campana, n_obs, n_skus, pct_con_descuento, variacion_jevons_pct
    FROM campana_bf_resumen
    WHERE fase_campana IN ('PRE_BF', 'BLACK_FRIDAY')
    ORDER BY retailer, fase_campana
""")
bf_prof = sql("""
    SELECT retailer,
           CASE WHEN dt <= DATE '2026-11-26' THEN 'PRE_BF' ELSE 'BLACK_FRIDAY' END AS fase_campana,
           ROUND(median((list_price - selling_price) / list_price * 100.0), 2) AS desc_med_pct
    FROM precios
    WHERE NOT coalesce(es_marketplace, false)
      AND selling_price > 0
      AND list_price > selling_price + 0.005
    GROUP BY ALL
""")
bf_df = bf_df.merge(bf_prof, on=["retailer", "fase_campana"], how="left")
for row in bf_df.itertuples(index=False):
    pref = "bf_pre" if row.fase_campana == "PRE_BF" else "bf_day"
    cifra(f"{pref}_desc_pct_{row.retailer}", float(row.pct_con_descuento), 2)
    cifra(f"{pref}_jevons_{row.retailer}", float(row.variacion_jevons_pct), 2)
    cifra(f"{pref}_prof_med_{row.retailer}", float(row.desc_med_pct), 2)

aud_meta = sql("""
    SELECT count(*) AS filas,
           max(n_obs_30d) AS max_obs_30d,
           count(*) FILTER (WHERE n_obs_30d >= 10) AS filas_regla_30d,
           count(*) FILTER (WHERE es_descuento_ficticio) AS total_saltos_7d,
           count(*) FILTER (WHERE dt = $ult AND es_descuento_ficticio) AS bf_saltos_7d
    FROM auditoria_ofertas_30d
""", ult=ULT).iloc[0]
cifra("aud_max_obs_30d", int(aud_meta.max_obs_30d))
cifra("aud_filas_regla_30d", int(aud_meta.filas_regla_30d))
cifra("aud_saltos_7d_total", int(aud_meta.total_saltos_7d))
cifra("aud_saltos_7d_bf", int(aud_meta.bf_saltos_7d))

aud_ret = sql("""
    SELECT retailer,
           count(*) FILTER (WHERE es_descuento_ficticio) AS saltos_7d_total,
           count(*) FILTER (WHERE dt = $ult AND es_descuento_ficticio) AS saltos_7d_bf,
           ROUND(median(list_price_inflado_pct) FILTER (WHERE es_descuento_ficticio), 1) AS inflado_med_pct
    FROM auditoria_ofertas_30d
    GROUP BY retailer
""", ult=ULT).set_index("retailer").reindex(CADENAS)
for r in CADENAS:
    cifra(f"aud_saltos_7d_{r}", int(aud_ret.loc[r, "saltos_7d_total"]))
    cifra(f"aud_saltos_7d_bf_{r}", int(aud_ret.loc[r, "saltos_7d_bf"]))

display(bf_df)
display(aud_ret)

# %%
# Fig. 6 — Canasta INEI, promociones multicombo y corte Black Friday (27 nov)
fig, axes = plt.subplots(1, 3, figsize=(15.5, 4.8), layout="constrained")

ax = axes[0]
x = np.arange(len(CADENAS)); w = 0.36
ax.bar(x - w / 2, inei_df.costo_lider, w, color="0.65", label="Marca líder")
ax.bar(x + w / 2, inei_df.costo_propia, w, color=[COLOR[r] for r in CADENAS], label="Marca propia")
ax.set_xticks(x, [ETQ[r] for r in CADENAS])
ax.set(title=f"Canasta INEI S/ mes ({ULT})", ylabel="Costo mensual ponderado (S/)", ylim=(0, inei_df.costo_lider.max() * 1.18))
for i, r in enumerate(CADENAS):
    ax.text(i + w / 2, inei_df.loc[r, "costo_propia"] + 15, f"-{inei_df.loc[r, 'ahorro_pct']:.1f}%",
            ha="center", va="bottom", fontsize=8.5, fontweight="bold", color=COLOR[r])
ax.legend(loc="upper left", fontsize=8.5)

ax = axes[1]
bars = ax.barh(np.arange(len(CADENAS)), mc_res.pct_mc, color=[COLOR[r] for r in CADENAS])
ax.set_yticks(np.arange(len(CADENAS)), [ETQ[r] for r in CADENAS]); ax.invert_yaxis()
ax.set(title=f"Multicombo en catálogo ({ULT})", xlabel="% SKUs propios con multicombo", xlim=(0, max(mc_res.pct_mc.max() * 1.45, 5.0)))
for i, r in enumerate(CADENAS):
    ax.text(mc_res.loc[r, "pct_mc"] + 0.08, i,
            f"{mc_res.loc[r, 'pct_mc']:.2f}% ({int(mc_res.loc[r, 'skus_mc'])} SKUs · -{mc_res.loc[r, 'ahorro_eff_med']:.1f}% eff.)",
            va="center", fontsize=8)

ax = axes[2]
bf_piv = bf_df.pivot(index="retailer", columns="fase_campana", values="pct_con_descuento").reindex(CADENAS)
ax.bar(x - w / 2, bf_piv["PRE_BF"], w, color="0.72", label="Pre-BF (15–26 nov)")
ax.bar(x + w / 2, bf_piv["BLACK_FRIDAY"], w, color=[COLOR[r] for r in CADENAS], label="Black Friday (27 nov)")
ax.set_xticks(x, [ETQ[r] for r in CADENAS])
ax.set(title="Incidencia de descuento: Pre-BF vs. 27 nov", ylabel="% filas con descuento abierto", ylim=(0, 62))
for i, r in enumerate(CADENAS):
    jv = bf_df[(bf_df.retailer == r) & (bf_df.fase_campana == "BLACK_FRIDAY")]["variacion_jevons_pct"].iloc[0]
    ax.text(i + w / 2, bf_piv.loc[r, "BLACK_FRIDAY"] + 1.2, f"{bf_piv.loc[r, 'BLACK_FRIDAY']:.1f}%\n({jv:+.2f}% Jev.)",
            ha="center", va="bottom", fontsize=7.8, fontweight="bold", color=COLOR[r])
ax.legend(loc="upper right", fontsize=8.5)

fig.suptitle("Fig. 6 — Canasta INEI, promociones multicombo y choque Black Friday (27 nov 2026)", fontweight="bold", x=0.01, ha="left")
guardar_fig(fig, "fig06_black_friday_inei_multicombo")

# %% [markdown]
# ## §7. Visualizaciones interactivas (Plotly) y exportación de cifras
#
# Cinco gráficos interactivos (exportados en HTML interactivo y PNG estático para el reporte):
# 1. **Treemap** de estructura de catálogo propio por cadena y departamento homologado.
# 2. **Scatter interactivo** de la canasta común de 4 tiendas (`mismo_producto`): precio mínimo vs. brecha (%) con hover enriquecido.
# 3. **Dumbbell / dispersión interactiva** de grupos equivalentes sin marca (brecha % frente al más barato por macro-categoría).
# 4. **Mapa de volatilidad vs. frecuencia de descuento** por departamento homologado y cadena.
# 5. **Corte Black Friday** por cadena (`Pre-BF` 15–26 nov vs. `Black Friday` 27 nov).

# %%
# Plotly 1: Treemap de catálogo propio (última captura)
tm_df = p_ult.groupby(["retailer", "depto_hom"], as_index=False).agg(skus=("sku_id", "count"), med_precio=("selling_price", "median"))
tm_df["cadena"] = tm_df.retailer.map(ETQ)
fig_p1 = px.treemap(
    tm_df, path=[px.Constant(f"Canal propio ({ULT})"), "cadena", "depto_hom"],
    values="skus", color="cadena", color_discrete_map=COLOR_ETQ,
    hover_data={"med_precio": ":.2f", "skus": ":,"},
    title=f"Estructura del catálogo propio por cadena y departamento homologado ({ULT})",
)
fig_p1.update_traces(textinfo="label+value+percent parent")
guardar_plotly(fig_p1, "plotly01_treemap_catalogo")

# %%
# Plotly 2: Scatter interactivo en B4 (precio mínimo vs brecha % máx/mín, n=270 productos)
b4_meta = sql("SELECT trade_item_id, brand, commercial_description FROM dim_trade_item").set_index("trade_item_id")
b4_sc = W_B4.copy()
b4_sc["pmin"] = b4_sc[CADENAS].min(axis=1)
b4_sc["pmax"] = b4_sc[CADENAS].max(axis=1)
b4_sc["brecha_pct"] = (b4_sc.pmax / b4_sc.pmin - 1) * 100
b4_sc["mas_barato"] = b4_sc[CADENAS].idxmin(axis=1).map(ETQ)
b4_sc = b4_sc.join(b4_meta)
fig_p2 = px.scatter(
    b4_sc.reset_index(), x="pmin", y="brecha_pct", color="mas_barato", color_discrete_map=COLOR_ETQ,
    hover_name="commercial_description",
    hover_data={"brand": True, "pmin": ":.2f", "pmax": ":.2f", "brecha_pct": ":.1f", "trade_item_id": False},
    log_x=True, render_mode="svg",
    labels={"pmin": "Precio mínimo en las 4 cadenas (S/, escala log)", "brecha_pct": "Brecha máx vs. mín (%)", "mas_barato": "Cadena más barata"},
    title=f"Dispersión de precios en la canasta común de 4 tiendas (n={len(b4_sc)} productos)",
)
guardar_plotly(fig_p2, "plotly02_scatter_b4")

# %%
# Plotly 3: Comparativa interactiva en grupos equivalentes (brecha vs más barato por cadena y macro-categoría)
eq_pl = (
    eq_3t.sort_values(["precio_por_unidad_base", "trade_item_id", "sku_id"], kind="mergesort")
    .drop_duplicates(["group_code", "retailer"])
    [["category_id", "group_code", "group_description", "retailer", "precio_por_unidad_base", "brecha_vs_barato_pct", "marca_norm"]]
    .rename(columns={"precio_por_unidad_base": "min_u", "brecha_vs_barato_pct": "brecha", "marca_norm": "marca"})
)
eq_pl["cadena"] = eq_pl.retailer.map(ETQ)
fig_p3 = px.strip(
    eq_pl, x="brecha", y="category_id", color="cadena", color_discrete_map=COLOR_ETQ,
    hover_name="group_description", hover_data={"min_u": ":.2f", "marca": True, "brecha": ":.1f"},
    labels={"brecha": "Brecha vs. opción más barata del grupo (%)", "category_id": "Macro-categoría", "cadena": "Cadena"},
    title=f"Brecha frente a la opción más barata por macro-categoría (equivalentes sin marca, {ULT})",
)
fig_p3.update_xaxes(range=[-2, 160])
guardar_plotly(fig_p3, "plotly03_equivalentes_brecha")

# %%
# Plotly 4: Volatilidad (hazard GLM cloglog venta/día) vs incidencia de descuento por departamento homologado y cadena
dept_map_sku = p_ult.set_index(["retailer", "sku_id"])["depto_hom"].to_dict()
tr["depto_hom"] = [dept_map_sku.get((r, s)) for r, s in zip(tr.retailer, tr.sku_id)]
tr_dep = tr[tr.depto_hom.notna()].copy()
tr_dep["celda"] = tr_dep["retailer"] + "||" + tr_dep["depto_hom"]
cnt_dep = tr_dep.groupby(["retailer", "depto_hom", "celda"], as_index=False).agg(n=("sku_id", "nunique"))
celdas_ok = cnt_dep.query("n >= 30")["celda"]
tr_dep_ok = tr_dep[tr_dep.celda.isin(celdas_ok)].copy()
mod_dep = smf.glm(
    "chg_sell ~ 0 + C(celda)", data=tr_dep_ok,
    family=sm.families.Binomial(link=sm.families.links.CLogLog()),
    offset=np.log(tr_dep_ok["gap"].to_numpy()),
).fit()
vol_dep = cnt_dep.query("n >= 30").copy()
vol_dep["tasa_dia_pct"] = [(1 - np.exp(-np.exp(mod_dep.params[f"C(celda)[{c}]"]))) * 100 for c in vol_dep.celda]
desc_dep = p_ult.groupby(["retailer", "depto_hom"], as_index=False).agg(pct_desc=("tiene_desc", lambda s: s.mean() * 100))
p4_df = vol_dep.merge(desc_dep, on=["retailer", "depto_hom"])
p4_df["cadena"] = p4_df.retailer.map(ETQ)
fig_p4 = px.scatter(
    p4_df, x="pct_desc", y="tasa_dia_pct", size="n", color="cadena", color_discrete_map=COLOR_ETQ,
    hover_name="depto_hom", hover_data={"n": ":,", "pct_desc": ":.1f", "tasa_dia_pct": ":.2f"},
    render_mode="svg",
    labels={"pct_desc": f"% SKUs con descuento ({ULT})", "tasa_dia_pct": "Tasa diaria de cambio de precio (%)", "cadena": "Cadena"},
    title="Dinamismo vs. intensidad promocional por departamento homologado",
)
guardar_plotly(fig_p4, "plotly04_volatilidad_vs_descuento")

# %%
# Plotly 5: Corte Black Friday (Pre-BF vs 27 nov) en descuento abierto vs variación Jevons
p5_df = bf_df.copy()
p5_df["cadena"] = p5_df.retailer.map(ETQ)
p5_df["fase"] = p5_df.fase_campana.map({"PRE_BF": "Pre-BF (15–26 nov)", "BLACK_FRIDAY": "Black Friday (27 nov)"})
fig_p5 = px.scatter(
    p5_df, x="pct_con_descuento", y="variacion_jevons_pct", color="cadena", symbol="fase",
    size="n_skus", color_discrete_map=COLOR_ETQ, render_mode="svg",
    hover_data={"desc_med_pct": ":.1f", "n_skus": ":,", "pct_con_descuento": ":.2f", "variacion_jevons_pct": ":.2f"},
    labels={"pct_con_descuento": "% filas con descuento abierto", "variacion_jevons_pct": "Variación Jevons vs. mediana Pre-BF (%)", "cadena": "Cadena", "fase": "Fase"},
    title="Choque Black Friday: incidencia de descuentos vs. deflación Jevons por cadena",
)
fig_p5.add_hline(y=0, line_dash="dash", line_color="gray")
guardar_plotly(fig_p5, "plotly05_black_friday_campana")

# %%
# Exportar todas las cifras registradas para auditoría automática del reporte Markdown
cifras_path = ASSETS / "cifras.json"
cifras_path.write_text(json.dumps(CIFRAS, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8")
print(f"Cifras exportadas: {len(CIFRAS)} claves -> {cifras_path.relative_to(REPO)}")
con.close()
