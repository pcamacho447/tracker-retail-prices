"""SSOT report/model-card markdown renderer (pure Python) and lazy Matplotlib diagnostic plots."""

from __future__ import annotations

from pathlib import Path
from typing import Any


def render_eval_report_md(metrics: dict[str, Any]) -> str:
    """Render eval_report.md strictly from metrics.json (SSOT)."""
    regime = str(metrics.get("regime", "BOOTSTRAP"))
    banner = str(metrics.get("status_banner", regime))
    prod_ready = bool(metrics.get("production_ready", False))
    cfg = metrics.get("config", {})
    splits = metrics.get("splits", {})
    audit = metrics.get("dataset_audit", {})
    models = metrics.get("models", {})
    sens = metrics.get("c_wait_sensitivity", [])
    disagg = metrics.get("disaggregated", {})
    qh = metrics.get("quantile_head", {})
    shap_top = metrics.get("shap_top_features", [])

    lines: list[str] = [
        "# Predicción de Caídas de Precio a 7 Días (\"Buy Now vs. Wait\") — Evaluación",
        "",
    ]
    if regime == "BOOTSTRAP":
        lines.extend(
            [
                f"> [!WARNING] **{banner}** — Historia corta ({splits.get('n_available_days', 0)} días). "
                "`production_ready = false`. Resultados provisionales hasta alcanzar >= 30 días y >= 3 folds walk-forward.",
                "",
            ]
        )

    lines.extend(
        [
            "## Resumen Ejecutivo",
            "",
            f"- **Régimen temporal:** `{regime}` (`production_ready={str(prod_ready).lower()}`)",
            f"- **Mejor modelo (selección interna):** `{metrics.get('best_model', 'N/A')}` | **Mejor GBDT:** `{metrics.get('best_gbdt', 'N/A')}`",
            f"- **Target:** caída >= `{float(cfg.get('drop_threshold', 0.10)) * 100:.0f}%` en `H={cfg.get('horizon_days', 7)}` días calendario (`price_basis={cfg.get('price_basis', 'selling_price')}`)",
            f"- **Holdout:** `{', '.join(splits.get('test_dates', []))}` | **Filas etiquetadas totales:** `{audit.get('n_labeled_rows', 0):,}` (tasa positiva `{float(audit.get('positive_rate', 0.0)) * 100:.2f}%`, stockouts `{audit.get('n_stockouts', 0):,}`)",
            "",
            "## Comparativa de Modelos en Holdout",
            "",
            "| Modelo | PR-AUC | P@Top1% | P@Top5% | P@Top10% | Brier | ECE | Umbral | Wait Rate | Ahorro Neto % | Ahorro Neto (S/) | Capture Ratio |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for name, m in models.items():
        lines.append(
            f"| `{name}` | {m['pr_auc']:.4f} | {m['p_at_top_1pct']:.4f} | {m['p_at_top_5pct']:.4f} | "
            f"{m['p_at_top_10pct']:.4f} | {m['brier']:.4f} | {m['ece']:.4f} | {m['threshold']:.2f} | "
            f"{m['wait_rate'] * 100:.2f}% | {m['net_savings_pct'] * 100:.3f}% | {m['net_savings_soles']:.2f} | "
            f"{m['capture_ratio'] * 100:.1f}% |"
        )

    lines.extend(
        [
            "",
            "## Sensibilidad a Costo de Espera (`c_wait`)",
            "",
            "| `c_wait` | Wait Rate | Ahorro Neto % | Ahorro Neto (S/) | Capture Ratio |",
            "|---:|---:|---:|---:|---:|",
        ]
    )
    for row in sens:
        lines.append(
            f"| {float(row['c_wait']) * 100:.1f}% | {float(row['wait_rate']) * 100:.2f}% | "
            f"{float(row['net_savings_pct']) * 100:.3f}% | {float(row['net_savings_soles']):.2f} | "
            f"{float(row['capture_ratio']) * 100:.1f}% |"
        )

    for sec_title, sec_key in (
        ("Desagregación por Retailer", "by_retailer"),
        ("Desagregación por Departamento (Top-10)", "by_departamento"),
        ("Desagregación por Match Cross-Retailer", "by_cross_match"),
    ):
        rows = disagg.get(sec_key, [])
        if rows:
            lines.extend(
                [
                    "",
                    f"## {sec_title}",
                    "",
                    "| Segmento | Filas | Tasa Positiva | PR-AUC | Wait Rate | Ahorro Neto % | Ahorro Neto (S/) |",
                    "|---|---:|---:|---:|---:|---:|---:|",
                ]
            )
            for r in rows:
                lines.append(
                    f"| `{r['segment']}` | {int(r['n_rows']):,} | {float(r['positive_rate']) * 100:.2f}% | "
                    f"{float(r['pr_auc']):.4f} | {float(r['wait_rate']) * 100:.2f}% | "
                    f"{float(r['net_savings_pct']) * 100:.3f}% | {float(r['net_savings_soles']):.2f} |"
                )

    if qh:
        lines.extend(
            [
                "",
                f"## Cabeza Cuantílica (`p10 / p50 / p90` sobre `{qh.get('family', 'N/A')}`)",
                "",
                f"- **Pinball p10:** `{qh.get('pinball_p10', 0.0):.5f}` | **Pinball p50:** `{qh.get('pinball_p50', 0.0):.5f}` | "
                f"**Pinball p90:** `{qh.get('pinball_p90', 0.0):.5f}` | **Cobertura 80%:** `{float(qh.get('interval_80_coverage', 0.0)) * 100:.2f}%`",
            ]
        )

    if shap_top:
        lines.extend(
            [
                "",
                "## Top Features (SHAP)",
                "",
                "| Feature | mean(\\|SHAP\\|) |",
                "|---|---:|",
            ]
        )
        for item in shap_top:
            lines.append(f"| `{item['feature']}` | {float(item['mean_abs_shap']):.6f} |")

    lines.extend(
        [
            "",
            "## Gráficos de Diagnóstico",
            "",
            "![Curvas Precision-Recall](assets/pr_curves.png)",
            "![Curvas de Calibración](assets/calibration_curves.png)",
            "![Ahorro Económico del Simulador](assets/simulator_savings.png)",
            "![Top Features SHAP](assets/shap_top_features.png)",
            "",
        ]
    )
    return "\n".join(lines)


def render_model_card_md(metrics: dict[str, Any]) -> str:
    """Render model_card.md strictly from metrics.json (SSOT)."""
    regime = str(metrics.get("regime", "BOOTSTRAP"))
    prod_ready = bool(metrics.get("production_ready", False))
    return "\n".join(
        [
            "# Model Card — Predicción de Caídas de Precio a 7 Días (\"Buy Now vs. Wait\")",
            "",
            f"- **Estado actual:** `{regime}` (`production_ready={str(prod_ready).lower()}`)",
            f"- **Mejor modelo:** `{metrics.get('best_model', 'N/A')}`",
            "- **Uso previsto:** Apoyo a decisión de compra (*Buy Now vs. Wait*) sobre canal propio de supermercados peruanos (`metro`, `plazavea`, `tottus`, `wong`).",
            "- **Garantías causales:** Features estrictamente `<= t` (ventanas `RANGE` calendario), target `DATE`-based (`t < d <= t+7d`), embargo estricto `H=7d`, exclusión de censura derecha y prohibición explícita de `campana_bf_resumen` y `productos.last_seen`.",
            "- **Criterio de promoción a producción (`WALK_FORWARD_READY`):** `>= 30` días de captura, `>= 3` folds walk-forward con embargo `H=7d` y superar al `heuristic_baseline` en ahorro neto (> 0) y `pr_auc` sobre holdout intacto.",
            "",
        ]
    )


def generate_diagnostic_plots(plot_payload: dict[str, Any], assets_dir: Path) -> list[Path]:
    """Generate 4 diagnostic PNG plots using lazy Matplotlib Agg backend."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    from sklearn.calibration import calibration_curve
    from sklearn.metrics import precision_recall_curve

    assets_dir.mkdir(parents=True, exist_ok=True)
    y_true = np.asarray(plot_payload["y_true"], dtype=np.int32)
    probs_map: dict[str, Any] = plot_payload["probs_by_model"]
    sim_map: dict[str, Any] = plot_payload["sim_by_model"]
    shap_top: list[dict[str, Any]] = plot_payload.get("shap_top_features", [])

    created: list[Path] = []

    # 1. PR Curves
    fig, ax = plt.subplots(figsize=(6, 4))
    for name, probs in probs_map.items():
        if len(y_true) > 0 and y_true.sum() > 0:
            prec, rec, _ = precision_recall_curve(y_true, np.asarray(probs, dtype=np.float64))
            ax.plot(rec, prec, label=name)
    ax.set_title("Precision-Recall Curves (Holdout)")
    ax.set_xlabel("Recall")
    ax.set_ylabel("Precision")
    ax.legend(fontsize=8)
    p1 = assets_dir / "pr_curves.png"
    fig.tight_layout()
    fig.savefig(p1, dpi=120)
    plt.close(fig)
    created.append(p1)

    # 2. Calibration Curves
    fig, ax = plt.subplots(figsize=(6, 4))
    ax.plot([0, 1], [0, 1], "k--", linewidth=1, label="Perfect")
    for name, probs in probs_map.items():
        if len(y_true) > 0 and len(np.unique(y_true)) > 1:
            prob_true, prob_pred = calibration_curve(y_true, np.clip(probs, 0.0, 1.0), n_bins=8, strategy="uniform")
            ax.plot(prob_pred, prob_true, marker="o", label=name)
    ax.set_title("Calibration Curves (Holdout)")
    ax.set_xlabel("Predicted Probability")
    ax.set_ylabel("Observed Frequency")
    ax.legend(fontsize=8)
    p2 = assets_dir / "calibration_curves.png"
    fig.tight_layout()
    fig.savefig(p2, dpi=120)
    plt.close(fig)
    created.append(p2)

    # 3. Simulator Net Savings
    fig, ax = plt.subplots(figsize=(6, 4))
    names = list(sim_map.keys())
    vals = [float(sim_map[n]["net_savings_pct"]) * 100.0 for n in names]
    ax.bar(names, vals)
    ax.axhline(0.0, color="black", linewidth=0.8)
    ax.set_title("Economic Simulator Net Savings (%)")
    ax.set_ylabel("Net Savings (%)")
    ax.tick_params(axis="x", rotation=20)
    p3 = assets_dir / "simulator_savings.png"
    fig.tight_layout()
    fig.savefig(p3, dpi=120)
    plt.close(fig)
    created.append(p3)

    # 4. SHAP Top Features
    fig, ax = plt.subplots(figsize=(6, 4))
    if shap_top:
        feats = [x["feature"] for x in reversed(shap_top)]
        imps = [float(x["mean_abs_shap"]) for x in reversed(shap_top)]
        ax.barh(feats, imps)
    ax.set_title("Top Features (mean |SHAP|)")
    ax.set_xlabel("mean(|SHAP|)")
    p4 = assets_dir / "shap_top_features.png"
    fig.tight_layout()
    fig.savefig(p4, dpi=120)
    plt.close(fig)
    created.append(p4)

    return created
