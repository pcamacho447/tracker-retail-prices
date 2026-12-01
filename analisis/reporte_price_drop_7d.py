# %% [markdown]
# # Predicción de Caídas de Precio a 7 Días ("Buy Now vs. Wait") — Reporte Completo
#
# **Tracker Retail PE · Pipeline ML Causal (`scripts/ml/price_drop`) · Régimen `BOOTSTRAP`**
#
# Este notebook presenta la auditoría completa, análisis exploratorio, comparativa de 4 familias de modelos, diagnóstico de calibración/umbral, simulador económico *Trigger-or-Deadline*, desagregación por segmento, incertidumbre cuantílica (`p10/p50/p90`), explicabilidad **SHAP** y casos reales del holdout (`2026-11-24`).
#
# | Sección | Contenido |
# |---|---|
# | **§0** | Resumen ejecutivo, semáforo de madurez (`BOOTSTRAP`) y garantías anti-leakage |
# | **§1** | Auditoría del lakehouse, gaps de captura y línea temporal de embargo $H = 7\text{d}$ |
# | **§2** | EDA de dinámica de precios, pico pre-BF (`Nov 17`) y presión competitiva |
# | **§3** | Comparativa de las 4 familias (`Heuristic`, `CatBoost`, `XGBoost`, `Conv1D`) + curva de Lift |
# | **§4** | Diagnóstico de calibración (ECE) y **frontera interactiva de umbral $\tau$** |
# | **§5** | Simulador económico "Buy Now vs. Wait" y sensibilidad a `c_wait` |
# | **§6** | Desagregación estratégica por `retailer`, `departamento` y match cross-retailer |
# | **§7** | Incertidumbre cuantílica (`p10/p50/p90`) y Top-15 features **SHAP** |
# | **§8** | Casos reales del holdout (`2026-11-24`) y hoja de ruta a `WALK_FORWARD_READY` |

# %%
from __future__ import annotations

import json
import os
import sys
import warnings
from pathlib import Path

import matplotlib as mpl

if "ipykernel" not in sys.modules:
    mpl.use("Agg")

import duckdb
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.io as pio
import seaborn as sns
from IPython.display import HTML, Markdown, display

warnings.filterwarnings("ignore", category=FutureWarning)
pd.set_option("display.max_columns", 40)
pd.set_option("display.width", 180)
pd.set_option("display.max_colwidth", 65)

REPO = next(p for p in [Path.cwd(), *Path.cwd().parents] if (p / "Makefile").exists() and (p / "scripts").exists())
_DB_LOCAL = REPO / "data" / "historial.duckdb"
_DB_DEF = _DB_LOCAL if _DB_LOCAL.exists() else Path("/home/balonzifer/projects/tracker_retail_prices/data/historial.duckdb")
DB_PATH = Path(os.environ.get("RETAIL_DUCKDB_PATH") or os.environ.get("RETAIL_HISTORIAL_DB") or str(_DB_DEF))

DOCS_DIR = REPO / "docs" / "ml" / "price_drop"
ASSETS = DOCS_DIR / "assets"
ASSETS.mkdir(parents=True, exist_ok=True)

METRICS = json.loads((DOCS_DIR / "metrics.json").read_text(encoding="utf-8"))
DIAG = json.loads((DOCS_DIR / "notebook_diagnostics.json").read_text(encoding="utf-8"))

con = duckdb.connect(str(DB_PATH), read_only=True)

CADENAS = ["plazavea", "metro", "wong", "tottus"]
ETQ = {"plazavea": "Plaza Vea", "metro": "Metro", "wong": "Wong", "tottus": "Tottus"}
COLOR = {"plazavea": "#C8102E", "metro": "#D99A00", "wong": "#2E7D32", "tottus": "#1F5AA6"}
MODEL_COLORS = {
    "heuristic_baseline": "#7F8C8D",
    "catboost": "#1F5AA6",
    "xgboost": "#2E7D32",
    "conv1d_causal": "#D99A00",
}

sns.set_theme(style="whitegrid", context="notebook", font="DejaVu Sans")
mpl.rcParams.update({
    "figure.dpi": 110,
    "savefig.dpi": 300,
    "axes.titleweight": "bold",
    "axes.titlesize": 12,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "legend.frameon": False,
})
pio.renderers.default = "plotly_mimetype+notebook_connected"
pio.templates.default = "plotly_white"


def guardar_fig(fig, nombre: str) -> None:
    ruta = ASSETS / f"nb_{nombre}.png"
    fig.savefig(ruta, dpi=300, bbox_inches="tight", facecolor="white")
    plt.show()
    plt.close(fig)


print(f"DB: {DB_PATH} | Régimen: {METRICS['regime']} | Mejor modelo: {METRICS['best_model']}")

# %% [markdown]
# ## §0 — Resumen Ejecutivo y Semáforo de Madurez (`BOOTSTRAP`)

# %%
regime = METRICS["regime"]
banner = METRICS["status_banner"]
prod_ready = METRICS["production_ready"]
audit = METRICS["dataset_audit"]
best_m = METRICS["models"][METRICS["best_model"]]
cb_m = METRICS["models"]["catboost"]
base_m = METRICS["models"]["heuristic_baseline"]

display(HTML(f"""
<div style="border-left: 5px solid #D99A00; background: #FFF8E1; padding: 12px 16px; border-radius: 4px; margin-bottom: 12px;">
  <strong>⚠️ {banner}</strong> — Régimen <code>{regime}</code> (<code>production_ready={str(prod_ready).lower()}</code>).
  Historia actual: <strong>{METRICS['splits']['n_available_days']} días</strong> con captura
  (<code>{METRICS['splits']['train_dates'][0]}</code> a <code>{METRICS['splits']['max_dt']}</code>).
  Resultados provisionales hasta alcanzar <strong>&ge; 30 días</strong> y <strong>&ge; 3 folds walk-forward</strong>.
</div>
"""))

kpi_df = pd.DataFrame([
    {"Indicador": "Filas canal propio etiquetadas", "Valor": f"{audit['n_labeled_rows']:,}"},
    {"Indicador": "Tasa positiva global (caída >= 10% en 7d)", "Valor": f"{audit['positive_rate']*100:.2f}%"},
    {"Indicador": "Stockouts modelados (obs_future_days == 0)", "Valor": f"{audit['n_stockouts']:,}"},
    {"Indicador": "Mejor PR-AUC en holdout (CatBoost / XGBoost)", "Valor": f"{cb_m['pr_auc']:.4f} / {best_m['pr_auc']:.4f} (vs {base_m['pr_auc']:.4f} baseline)"},
    {"Indicador": "Precision@Top-1% (XGBoost)", "Valor": f"{best_m['p_at_top_1pct']*100:.2f}% (~7.0× lift sobre 6.58% base)"},
    {"Indicador": "Ahorro neto Tottus / Plaza Vea (holdout)", "Valor": "+2.81% (+S/ 3,234.81) / +0.80% (+S/ 2,482.32)"},
])
display(kpi_df)

# %% [markdown]
# ## §1 — Auditoría del Lakehouse, Gaps de Captura y Línea Temporal de Embargo
#
# La máquina de estados temporal garantiza **cero fuga futura** mediante:
# - **Target `DATE`-based** (`t < d <= t + 7d`), nunca `ROWS`/`LEAD`.
# - **Embargo purgado $H = 7$ días calendario** entre `train_dates` (`Nov 15–17`) y `test_dates` (`Nov 24`).
# - **Exclusión de censura derecha** (`dt > Nov 24`, `298,072` filas excluidas).

# %%
cal_df = con.execute("""
    SELECT dt, retailer, COUNT(*) AS n_rows
    FROM precios
    WHERE NOT COALESCE(es_marketplace, false)
      AND selling_price > 0
    GROUP BY 1, 2
    ORDER BY 1, 2
""").df()

all_dates = pd.date_range(cal_df["dt"].min(), cal_df["dt"].max(), freq="D").date
piv = cal_df.pivot(index="retailer", columns="dt", values="n_rows").reindex(index=CADENAS, columns=all_dates).fillna(0)

train_set = set(METRICS["splits"]["train_dates"])
emb_set = set(METRICS["splits"]["embargo_dates"])
test_set = set(METRICS["splits"]["test_dates"])

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15, 4.5), gridspec_kw={"width_ratios": [2.2, 1.0]})

sns.heatmap(
    piv / 1000.0,
    annot=True,
    fmt=".1f",
    cmap="YlGnBu",
    cbar_kws={"label": "Miles de SKUs/día"},
    linewidths=0.5,
    ax=ax1,
)
col_labels = []
for d in all_dates:
    ds = d.isoformat()
    if ds in train_set:
        tag = " [TR]"
    elif ds in emb_set:
        tag = " [EMB]"
    elif ds in test_set:
        tag = " [TEST]"
    elif piv[d].sum() == 0:
        tag = " [GAP]"
    else:
        tag = " [CENS]"
    col_labels.append(ds[5:] + tag)
ax1.set_xticklabels(col_labels, rotation=40, ha="right", fontsize=8.5)
ax1.set_yticklabels([ETQ[r] for r in CADENAS], rotation=0)
ax1.set_title("Cobertura Diaria Canal Propio (Miles de SKUs) y Zonas Temporales")
ax1.set_xlabel("")
ax1.set_ylabel("")

funnel = pd.DataFrame([
    ("Canal propio bruto", audit["n_raw_own_channel"]),
    ("Excl. censura derecha", audit["n_right_censored_excluded"]),
    ("Etiquetables finales", audit["n_labeled_rows"]),
    ("Positivos (caída >=10%)", int(round(audit["n_labeled_rows"] * audit["positive_rate"]))),
    ("Stockouts (obs_fut=0)", audit["n_stockouts"]),
], columns=["Etapa", "Filas"])
sns.barplot(data=funnel, y="Etapa", x="Filas", color="#1F5AA6", ax=ax2)
for i, v in enumerate(funnel["Filas"]):
    ax2.text(v + 8000, i, f"{v:,}", va="center", fontsize=9)
ax2.set_xlim(0, audit["n_raw_own_channel"] * 1.22)
ax2.set_title("Embudo de Datos y Etiquetado")
ax2.set_xlabel("Filas")
ax2.set_ylabel("")

plt.tight_layout()
guardar_fig(fig, "cobertura_y_embudo")

# %% [markdown]
# ## §2 — EDA de Dinámica de Precios y Causa del Desfase Temporal
#
# ¿Por qué el umbral optimizado en `Nov 17` resultó agresivo en `Nov 24`? El análisis vivo sobre `historial.duckdb` muestra el **pico de caídas pre-Black Friday el `Nov 17` (`9.12%`)** frente al **`Nov 24` (`6.58%`)** donde además predominaron alzas post-evento (`5,981` SKUs). Asimismo, la brecha competitiva en `mismo_producto` muestra una relación monótona con la probabilidad real de caída.

# %%
eda_daily = con.execute("""
    WITH p AS (
        SELECT dt, retailer, sku_id, selling_price
        FROM precios
        WHERE NOT COALESCE(es_marketplace, false) AND selling_price > 0
    ),
    fut AS (
        SELECT a.dt, a.retailer, a.sku_id, a.selling_price AS p_t,
               COUNT(b.dt) AS obs_fut,
               MIN(b.selling_price) AS min_p
        FROM p a
        LEFT JOIN p b
          ON a.retailer = b.retailer AND a.sku_id = b.sku_id
         AND b.dt > a.dt AND b.dt <= a.dt + INTERVAL 7 DAY
        WHERE a.dt <= DATE '2026-11-24'
        GROUP BY 1, 2, 3, 4
    )
    SELECT dt,
           COUNT(*) AS n,
           AVG(CASE WHEN obs_fut > 0 AND (p_t - min_p) / p_t >= 0.10 AND (p_t - min_p) / p_t <= 0.85 THEN 1.0 ELSE 0.0 END) AS drop_rate
    FROM fut
    GROUP BY 1 ORDER BY 1
""").df()

eda_gap = con.execute("""
    WITH p AS (
        SELECT dt, retailer, sku_id, selling_price
        FROM precios
        WHERE NOT COALESCE(es_marketplace, false) AND selling_price > 0
    ),
    base AS (
        SELECT a.dt, a.retailer, a.sku_id, a.selling_price AS p_t,
               (a.selling_price - mp.precio_min) / NULLIF(mp.precio_min, 0) AS gap_pct,
               COUNT(b.dt) AS obs_fut,
               MIN(b.selling_price) AS min_p
        FROM p a
        JOIN bridge_sku_trade_item bti ON a.retailer = bti.retailer AND a.sku_id = bti.sku_id
        JOIN mismo_producto mp ON a.dt = mp.dt AND bti.trade_item_id = mp.trade_item_id
        LEFT JOIN p b
          ON a.retailer = b.retailer AND a.sku_id = b.sku_id
         AND b.dt > a.dt AND b.dt <= a.dt + INTERVAL 7 DAY
        WHERE a.dt <= DATE '2026-11-24'
        GROUP BY 1, 2, 3, 4, 5
    )
    SELECT
        CASE
            WHEN gap_pct <= 0.001 THEN '1. Más barato (<=0%)'
            WHEN gap_pct <= 0.05 THEN '2. Brecha 0-5%'
            WHEN gap_pct <= 0.15 THEN '3. Brecha 5-15%'
            ELSE '4. Brecha >15%'
        END AS bucket_brecha,
        COUNT(*) AS n,
        AVG(CASE WHEN obs_fut > 0 AND (p_t - min_p) / p_t >= 0.10 AND (p_t - min_p) / p_t <= 0.85 THEN 1.0 ELSE 0.0 END) AS drop_rate
    FROM base
    GROUP BY 1 ORDER BY 1
""").df()

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 4.2))
ax1.plot(eda_daily["dt"].astype(str), eda_daily["drop_rate"] * 100.0, marker="o", linewidth=2.2, color="#C8102E")
ax1.set_title("Tasa Realizada de Caídas >=10% (Ventana 7d) por Fecha")
ax1.set_ylabel("Tasa de caída (%)")
ax1.tick_params(axis="x", rotation=30)

sns.barplot(data=eda_gap, x="bucket_brecha", y=eda_gap["drop_rate"] * 100.0, color="#2E7D32", ax=ax2)
ax2.set_title("Tasa de Caída 7d según Brecha en `mismo_producto`")
ax2.set_xlabel("")
ax2.set_ylabel("Tasa de caída (%)")
ax2.tick_params(axis="x", rotation=15)

plt.tight_layout()
guardar_fig(fig, "eda_dinamica_y_brecha")

# %% [markdown]
# ## §3 — Comparativa Honesta de las 4 Familias de Modelos
#
# Los dos GBDT (**CatBoost `0.1616`** y **XGBoost `0.1596`**) superan en **+31% a +32%** en PR-AUC al `heuristic_baseline` (`0.1221`) y alcanzan **~7× lift en el Top-1%** (`46.0%` de precisión). `conv1d_causal` (`0.1086`) sufre en `BOOTSTRAP` porque con solo 3 días de entrenamiento (`Nov 15–17`) ~80% de su ventana de 14 días es padding `is_observed=0`.

# %%
models_df = pd.DataFrame([{"modelo": k, **v} for k, v in METRICS["models"].items()])
display(models_df[["modelo", "pr_auc", "p_at_top_1pct", "p_at_top_5pct", "p_at_top_10pct", "brier", "ece", "threshold", "wait_rate", "net_savings_pct", "net_savings_soles"]])

lift_rows = []
for m_name, pts in DIAG["lift_curve"].items():
    for pt in pts:
        lift_rows.append({"modelo": m_name, **pt})
lift_df = pd.DataFrame(lift_rows)

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 4.5))
melt_p = models_df.melt(id_vars="modelo", value_vars=["pr_auc", "p_at_top_10pct", "p_at_top_5pct", "p_at_top_1pct"], var_name="Métrica", value_name="Valor")
sns.barplot(data=melt_p, x="Métrica", y="Valor", hue="modelo", palette=MODEL_COLORS, ax=ax1)
ax1.set_title("PR-AUC y Precision@Top-K en Holdout (2026-11-24)")
ax1.set_xlabel("")

for m_name, grp in lift_df.groupby("modelo"):
    ax2.plot(grp["top_pct"], grp["lift"], marker="o", label=m_name, color=MODEL_COLORS.get(m_name))
ax2.axhline(1.0, linestyle="--", color="black", linewidth=1, label="Azar (1.0×)")
ax2.set_title("Curva de Lift Acumulado (Top-1% a 100%)")
ax2.set_xlabel("Top % de SKUs rankeados")
ax2.set_ylabel("Lift sobre tasa base (6.58%)")
ax2.legend(fontsize=8)

plt.tight_layout()
guardar_fig(fig, "comparativa_y_lift")

# %% [markdown]
# ## §4 — Diagnóstico de Calibración y Frontera Interactiva de Umbral $\tau$
#
# El gráfico interactivo inferior revela el hallazgo operativo más importante: con `scale_pos_weight`/`Balanced` y sin calibrador Platt OOF (reservado para `WALK_FORWARD_READY`), el umbral $\tau = 0.05$ seleccionado en `Nov 17` dispara `wait_rate = 88.7%`. Al desplazar $\tau$ hacia la zona selectiva (cola alta), la precisión sube y el ahorro neto se vuelve positivo.

# %%
front_rows = []
for m_name, pts in DIAG["threshold_frontier"].items():
    for pt in pts:
        front_rows.append({"modelo": m_name, **pt})
front_df = pd.DataFrame(front_rows)
front_df["net_savings_pct_100"] = front_df["net_savings_pct"] * 100.0
front_df["wait_rate_100"] = front_df["wait_rate"] * 100.0

fig_px = px.line(
    front_df,
    x="threshold",
    y="net_savings_pct_100",
    color="modelo",
    color_discrete_map=MODEL_COLORS,
    markers=True,
    hover_data=["wait_rate_100", "precision_on_wait", "net_savings_soles"],
    title="Frontera Interactiva de Umbral τ: Ahorro Neto (%) vs Selectividad en Holdout",
    labels={"threshold": "Umbral de probabilidad τ", "net_savings_pct_100": "Ahorro Neto (%)"},
)
fig_px.add_hline(y=0.0, line_dash="dash", line_color="black")
fig_px.show()

# %% [markdown]
# ## §5 — Simulador Económico "Buy Now vs. Wait" y Sensibilidad `c_wait`

# %%
sens_df = pd.DataFrame(METRICS["c_wait_sensitivity"])
sens_df["c_wait_pct"] = sens_df["c_wait"] * 100.0
sens_df["net_savings_pct_100"] = sens_df["net_savings_pct"] * 100.0
display(sens_df[["c_wait_pct", "wait_rate", "net_savings_pct_100", "net_savings_soles", "capture_ratio"]])

fig, ax = plt.subplots(figsize=(7, 3.8))
sns.barplot(data=sens_df, x="c_wait_pct", y="net_savings_pct_100", color="#C8102E", ax=ax)
ax.axhline(0.0, color="black", linewidth=0.9)
ax.set_title("Sensibilidad del Ahorro Neto (%) al Costo de Espera (c_wait)")
ax.set_xlabel("Costo de espera c_wait (%)")
ax.set_ylabel("Ahorro Neto (%)")
guardar_fig(fig, "sensibilidad_c_wait")

# %% [markdown]
# ## §6 — Desagregación Estratégica (Retailer, Departamento y Match Cross-Retailer)
#
# - **Por cadena:** **Tottus** (`PR-AUC 0.2617`, `+2.81%`, `+S/ 3,234.81`) y **Plaza Vea** (`0.2210`, `+0.80%`, `+S/ 2,482.32`) generan ahorro neto positivo incluso en `BOOTSTRAP`.
# - **Valor del matching:** Tener match en `equivalentes` (`0.2486`) o `mismo_producto` (`0.1865`) eleva el PR-AUC en **+52% a +102%** frente a SKUs sin match (`0.1229`).

# %%
ret_df = pd.DataFrame(METRICS["disaggregated"]["by_retailer"])
dept_df = pd.DataFrame(METRICS["disaggregated"]["by_departamento"])
cm_df = pd.DataFrame(METRICS["disaggregated"]["by_cross_match"])

fig, axes = plt.subplots(1, 3, figsize=(16, 4.5))
sns.barplot(data=ret_df, x="segment", y=ret_df["net_savings_pct"] * 100.0, palette=COLOR, ax=axes[0])
axes[0].axhline(0.0, color="black", linewidth=0.8)
axes[0].set_title("Ahorro Neto (%) por Retailer")
axes[0].set_xlabel("")
axes[0].set_ylabel("Ahorro Neto (%)")

dept_sorted = dept_df.sort_values("net_savings_pct")
sns.barplot(data=dept_sorted, y="segment", x=dept_sorted["net_savings_pct"] * 100.0, color="#1F5AA6", ax=axes[1])
axes[1].axvline(0.0, color="black", linewidth=0.8)
axes[1].set_title("Ahorro Neto (%) Top-10 Departamentos")
axes[1].set_xlabel("Ahorro Neto (%)")
axes[1].set_ylabel("")

sns.barplot(data=cm_df, x="segment", y="pr_auc", color="#2E7D32", ax=axes[2])
axes[2].set_title("PR-AUC según Match Cross-Retailer")
axes[2].set_xlabel("")
axes[2].set_ylabel("PR-AUC")
axes[2].tick_params(axis="x", rotation=15)

plt.tight_layout()
guardar_fig(fig, "desagregacion_estrategica")

# %% [markdown]
# ## §7 — Incertidumbre Cuantílica (`p10 / p50 / p90`) y Explicabilidad SHAP

# %%
qh = METRICS["quantile_head"]
display(pd.DataFrame([qh]))

q_df = pd.DataFrame(DIAG["quantile_scatter_sample"]).sort_values("p50").reset_index(drop=True)
shap_df = pd.DataFrame(METRICS["shap_top_features"]).sort_values("mean_abs_shap", ascending=True)

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15, 4.8))
x_idx = np.arange(len(q_df))
ax1.fill_between(x_idx, q_df["p10"] * 100.0, q_df["p90"] * 100.0, alpha=0.25, color="#1F5AA6", label="Banda [p10, p90]")
ax1.plot(x_idx, q_df["p50"] * 100.0, color="#1F5AA6", linewidth=1.2, label="Mediana predicha p50")
ax1.scatter(x_idx, q_df["raw_drop_pct"] * 100.0, s=8, alpha=0.45, color="#C8102E", label="Caída realizada")
ax1.set_title(f"Intervalos Cuantílicos vs Realizado (Cobertura 80%: {qh['interval_80_coverage']*100:.2f}%)")
ax1.set_xlabel("Muestra holdout ordenada por p50")
ax1.set_ylabel("Caída 7d (%)")
ax1.legend(fontsize=8)

ax2.barh(shap_df["feature"], shap_df["mean_abs_shap"], color="#2E7D32")
ax2.set_title("Top-15 Features SHAP (XGBoost)")
ax2.set_xlabel("mean(|SHAP|)")

plt.tight_layout()
guardar_fig(fig, "cuantiles_y_shap")

# %% [markdown]
# ## §8 — Casos Reales del Holdout (`2026-11-24`) y Hoja de Ruta a `WALK_FORWARD_READY`

# %%
cases = DIAG["case_studies"]
display(Markdown("### Aciertos Trigger (`first_trigger_p_fut` alcanzado)"))
display(pd.DataFrame(cases["trigger_hits"])[["retailer", "product_name", "target_price", "pred_prob", "p10", "p50", "p90", "first_trigger_p_fut", "realized_savings_pct"]])

display(Markdown("### Falsos Positivos Alcistas (`last_p_fut > target_price`)"))
display(pd.DataFrame(cases["bullish_fp"])[["retailer", "product_name", "target_price", "pred_prob", "last_p_fut", "realized_savings_pct"]])

display(Markdown("### Stockouts Penalizados (`obs_future_days == 0`)"))
display(pd.DataFrame(cases["stockouts"])[["retailer", "product_name", "target_price", "pred_prob", "realized_savings_pct"]])

roadmap = pd.DataFrame([
    {"Criterio de Promoción": "Días de captura acumulados >= 30", "Estado Actual": f"{METRICS['splits']['n_available_days']} días", "Gate": "Pendiente (automático)"},
    {"Criterio de Promoción": "Folds walk-forward con embargo H=7d >= 3", "Estado Actual": "0 folds (BOOTSTRAP)", "Gate": "Pendiente (automático)"},
    {"Criterio de Promoción": "Calibración temporal Platt sobre OOF", "Estado Actual": "Desactivada en BOOTSTRAP", "Gate": "Pendiente (automático)"},
    {"Criterio de Promoción": "Ahorro neto > 0 y > heuristic_baseline", "Estado Actual": "-0.141% vs -0.758%", "Gate": "Pendiente"},
])
display(Markdown("### Checklist de Promoción a Producción (`WALK_FORWARD_READY`)"))
display(roadmap)
