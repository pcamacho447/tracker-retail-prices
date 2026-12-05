"""Recalibración controlada (v2.1) y gates de no-regresión sobre test congelado."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from scripts.matching import load_rules
from scripts.matching.comparador import compare_extracted_v1
from scripts.matching.extractor import CompiledRules, extract_record_v1
from scripts.matching.fs_model import _tfidf_cos
from scripts.ml.features import (
    _infer_pareja_tiendas,
    assert_no_entity_leakage,
    assert_no_split_leakage,
    build_entity_groups,
    build_pair_text,
    extract_pair_features,
    has_critical_a3_conflict,
    jaro_winkler_similarity,
    load_split_datasets,
    macro_categoria,
)


def _load_idf_table(base_dir: Path | None = None) -> dict[str, float]:
    """Carga la tabla IDF desde config/matching/idf_v0.json o fixtures."""
    candidates: list[Path] = []
    if base_dir is not None:
        base = Path(base_dir)
        candidates.extend([
            base / "idf_v0.json",
            base / "config" / "matching" / "idf_v0.json",
            base / "tests" / "fixtures" / "matching" / "idf_v0.json",
        ])
    repo_root = Path(__file__).resolve().parents[2]
    candidates.extend([
        repo_root / "config" / "matching" / "idf_v0.json",
        repo_root / "tests" / "fixtures" / "matching" / "idf_v0.json",
    ])
    for p in candidates:
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8"))
    return {}


def verify_sello_integrity(fixtures_dir: Path) -> None:
    """Verifica SHA-256 de los archivos declarados en `sello.json`; falla cerrado si falta o difiere."""
    fdir = Path(fixtures_dir)
    sello_path = fdir / "sello.json"
    if not sello_path.exists():
        raise FileNotFoundError(f"Falta sello.json en {fdir}")
    sello = json.loads(sello_path.read_text(encoding="utf-8"))
    archivos = sello.get("archivos") or {}
    if not isinstance(archivos, dict) or not archivos:
        raise ValueError(f"sello.json inválido o sin 'archivos' en {fdir}")
    for fname, expected_sha in archivos.items():
        fpath = fdir / fname
        if not fpath.exists():
            raise FileNotFoundError(f"Archivo faltante declarado en sello.json: {fpath}")
        actual_sha = hashlib.sha256(fpath.read_bytes()).hexdigest()
        if actual_sha != expected_sha:
            raise ValueError(
                f"SHA-256 mismatch para {fname}: esperado={expected_sha}, actual={actual_sha}"
            )


def _featurize_human_rows(
    human_path: Path,
    idf_map: dict[str, float] | None = None,
) -> list[dict[str, Any]]:
    if not human_path.exists():
        return []
    compiled = CompiledRules(load_rules())
    idf = idf_map if idf_map is not None else _load_idf_table(human_path.parent)
    out: list[dict[str, Any]] = []
    for line in human_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        it = json.loads(line)
        if it.get("etiqueta") not in ("MATCH", "NON_MATCH"):
            continue
        sa = it.get("a") or {}
        sb = it.get("b") or {}
        ea = extract_record_v1(sa.get("raw_name"), sa.get("brand"), sa.get("measurement_unit"), compiled)
        eb = extract_record_v1(sb.get("raw_name"), sb.get("brand"), sb.get("measurement_unit"), compiled)
        g = compare_extracted_v1(sa, ea, sb, eb, compiled)
        ta = build_pair_text(sa.get("raw_name"), sa.get("brand"), ea)
        tb = build_pair_text(sb.get("raw_name"), sb.get("brand"), eb)
        jw_v = jaro_winkler_similarity(ta, tb)
        tf_v = _tfidf_cos(ea["canon"], eb["canon"], idf) if idf else jw_v

        depto = it.get("departamento") or sa.get("departamento") or sb.get("departamento")
        cat = it.get("categoria") or macro_categoria(depto)
        ret_a = str(sa.get("retailer") or "").strip().lower()
        raw_other = it.get("other_retailers")
        if isinstance(raw_other, list) and raw_other:
            other_rets = {str(r).strip().lower() for r in raw_other if str(r).strip()}
        else:
            ret_b = str(sb.get("retailer") or "").strip().lower()
            other_rets = {ret_b} if ret_b else set()
        pareja = _infer_pareja_tiendas(ret_a, other_rets)

        feats = extract_pair_features(
            side_a=sa,
            ext_a=ea,
            side_b=sb,
            ext_b=eb,
            guards=g,
            tfidf=tf_v,
            jw=jw_v,
            categoria=cat,
            pareja_tiendas=pareja,
        )
        sp = it.get("sampling_prob")
        w = 1.0 / max(float(sp), 0.05) if isinstance(sp, int | float) and float(sp) > 0 else 1.0
        out.append({
            **it,
            "y": 1 if it["etiqueta"] == "MATCH" else 0,
            "sample_weight_ipw": min(w, 20.0),
            "text_a": ta,
            "text_b": tb,
            "g_combo": bool(g.get("g_combo", False)),
            "g_al_peso": bool(g.get("g_al_peso", False)),
            "has_a3_conflict": bool(g.get("has_a3_conflict", False)),
            **feats,
        })
    return out


def check_recalibration_gates(
    test_metrics_z36: dict[str, Any],
    test_metrics_global: dict[str, Any],
    *,
    min_pr_auc_z36: float = 0.9800,
    max_ece_z36: float = 0.0450,
    max_logloss_global: float = 0.3400,
) -> tuple[bool, list[str]]:
    """Verifica gates fail-closed de no-regresión sobre el split de test congelado."""
    failures: list[str] = []
    if float(test_metrics_z36.get("pr_auc", 0.0)) < min_pr_auc_z36:
        failures.append(f"PR-AUC(Z3-Z6)={test_metrics_z36.get('pr_auc')} < {min_pr_auc_z36}")
    if float(test_metrics_z36.get("ece", 1.0)) > max_ece_z36:
        failures.append(f"ECE(Z3-Z6)={test_metrics_z36.get('ece')} > {max_ece_z36}")
    if float(test_metrics_global.get("logloss", 9.0)) > max_logloss_global:
        failures.append(f"LogLoss(Global)={test_metrics_global.get('logloss')} > {max_logloss_global}")
    return len(failures) == 0, failures


def _split_human_group_aware(
    h_rows: list[dict[str, Any]],
    train_frac: float = 0.8,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Divide filas humanas en 80/20 por grupo de entidad sin cruzar entidades entre splits."""
    groups = build_entity_groups(h_rows)
    by_group: dict[str, list[dict[str, Any]]] = {}
    for row, grp in zip(h_rows, groups, strict=True):
        by_group.setdefault(grp, []).append(row)
    ordered_groups = sorted(by_group.keys())
    n_train_groups = max(1, int(round(len(ordered_groups) * train_frac)))
    train_groups = set(ordered_groups[:n_train_groups])
    h_train = [r for g in ordered_groups if g in train_groups for r in by_group[g]]
    h_cal = [r for g in ordered_groups if g not in train_groups for r in by_group[g]]
    return h_train, h_cal


def run_recalibration(
    *,
    base_model_dir: Path,
    fixtures_dir: Path,
    human_labels_path: Path | None,
    out_dir: Path,
    strict_gates: bool = False,
    mode: str = "recalibrate",
    min_human_retrain: int = 200,
    min_class_retrain: int = 25,
) -> dict[str, Any]:
    if mode not in ("recalibrate", "retrain"):
        raise ValueError(f"Modo no soportado: {mode}")

    import numpy as np

    from scripts.ml.features import CATEGORICAL_FEATURES, build_feature_dataframe
    from scripts.ml.scorer import load_ml_scorer, save_ml_bundle
    from scripts.ml.train_matcher import (
        _fit_gbdt_with_inner_cv,
        evaluate_binary_predictions,
        fit_calibrators_oof,
        search_n3_threshold,
    )

    verify_sello_integrity(fixtures_dir)
    bundle = load_ml_scorer(base_model_dir)
    splits = load_split_datasets(fixtures_dir)
    idf_map = _load_idf_table(fixtures_dir)
    h_rows = _featurize_human_rows(human_labels_path, idf_map=idf_map) if human_labels_path is not None else []

    assert_no_split_leakage(splits)
    if h_rows:
        assert_no_entity_leakage({"human_H": h_rows, "test": splits["test"]})

    active_model = bundle._model

    if mode == "retrain":
        n_pos = sum(1 for r in h_rows if int(r["y"]) == 1)
        n_neg = sum(1 for r in h_rows if int(r["y"]) == 0)
        if len(h_rows) < min_human_retrain or n_pos < min_class_retrain or n_neg < min_class_retrain:
            return {
                "promoted": False,
                "mode": "retrain",
                "gates_passed": False,
                "gate_failures": [
                    f"Insuficientes etiquetas humanas para retrain: total={len(h_rows)} (min={min_human_retrain}), "
                    f"pos={n_pos} (min={min_class_retrain}), neg={n_neg} (min={min_class_retrain})"
                ],
                "n_human_labels": len(h_rows),
            }

        h_train, h_cal = _split_human_group_aware(h_rows, train_frac=0.8)
        train_pool = [r for r in splits["entrenamiento"] if not has_critical_a3_conflict(r)] + h_train
        cal_pool = [r for r in splits["calibracion"] if not has_critical_a3_conflict(r)] + h_cal

        is_cb = bundle.scorer_name == "catboost"
        X_tr = build_feature_dataframe(
            train_pool,
            bundle.feature_columns,
            CATEGORICAL_FEATURES,
            bundle.category_vocab,
            for_catboost=is_cb,
        )
        y_tr = [int(r["y"]) for r in train_pool]
        w_tr = [float(r.get("sample_weight_ipw", 1.0)) for r in train_pool]
        groups_tr = build_entity_groups(train_pool)
        cat_cols = [c for c in bundle.feature_columns if c in set(CATEGORICAL_FEATURES)]
        active_model = _fit_gbdt_with_inner_cv(
            bundle.scorer_name,
            X_tr,
            y_tr,
            w_tr,
            groups_tr,
            cat_cols=cat_cols,
        )

        # Verificar no-regresión relativa vs modelo base en h_cal
        if h_cal:
            X_hcal = build_feature_dataframe(
                h_cal,
                bundle.feature_columns,
                CATEGORICAL_FEATURES,
                bundle.category_vocab,
                for_catboost=is_cb,
            )
            y_hcal = [int(r["y"]) for r in h_cal]
            base_hcal_probs = bundle.score_raw(h_cal)
            new_hcal_probs = [float(p) for p in active_model.predict_proba(X_hcal)[:, 1]]
            m_base_hcal = evaluate_binary_predictions(y_hcal, base_hcal_probs)
            m_new_hcal = evaluate_binary_predictions(y_hcal, new_hcal_probs)
            if float(m_new_hcal["logloss"]) > float(m_base_hcal["logloss"]) + 1e-6:
                return {
                    "promoted": False,
                    "mode": "retrain",
                    "gates_passed": False,
                    "gate_failures": [
                        f"Regresión relativa en h_cal: new_logloss={m_new_hcal['logloss']} > base_logloss={m_base_hcal['logloss']}"
                    ],
                    "n_human_labels": len(h_rows),
                }

        def _score_raw_active(rows: list[dict[str, Any]]) -> list[float]:
            if not rows:
                return []
            X_r = build_feature_dataframe(
                rows,
                bundle.feature_columns,
                CATEGORICAL_FEATURES,
                bundle.category_vocab,
                for_catboost=is_cb,
            )
            return [float(p) for p in active_model.predict_proba(X_r)[:, 1]]
    else:
        cal_pool = [r for r in splits["calibracion"] if not has_critical_a3_conflict(r)] + h_rows
        _score_raw_active = bundle.score_raw

    y_cal = [int(r["y"]) for r in cal_pool]
    raw_cal = _score_raw_active(cal_pool)
    groups_cal = build_entity_groups(cal_pool)
    weights_cal = [float(r.get("sample_weight_ipw", 1.0)) for r in cal_pool]

    cal_name, calibrator, cal_metrics = fit_calibrators_oof(
        y_cal,
        raw_cal,
        groups=groups_cal,
        sample_weights=weights_cal,
        allow_isotonic=(len(cal_pool) >= 500),
    )
    cal_probs = [float(p) for p in calibrator.transform(raw_cal)]
    pos_cal = [p for p, y in zip(cal_probs, y_cal, strict=True) if y == 1]
    t_low = float(np.clip(np.percentile(pos_cal, 5), 0.05, 0.40)) if pos_cal else bundle.umbral_abstencion_bajo
    n3_info = search_n3_threshold(cal_probs, y_cal, min_support=10, require_wilson_lower=0.97)

    test_rows = splits["test"]
    test_z36 = [r for r in test_rows if str(r.get("zona") or "") in ("Z3", "Z4", "Z5", "Z6")]
    raw_test = _score_raw_active(test_rows)
    cal_test = [float(p) for p in calibrator.transform(raw_test)]
    m_global = evaluate_binary_predictions([int(r["y"]) for r in test_rows], cal_test)

    raw_z36 = _score_raw_active(test_z36)
    cal_z36 = [float(p) for p in calibrator.transform(raw_z36)]
    m_z36 = evaluate_binary_predictions([int(r["y"]) for r in test_z36], cal_z36)

    gates_ok, gate_failures = check_recalibration_gates(m_z36, m_global)
    if strict_gates and not gates_ok:
        return {
            "promoted": False,
            "mode": mode,
            "gates_passed": False,
            "gate_failures": gate_failures,
            "calibrator_selected": cal_name,
            "test_z36": m_z36,
            "test_global": m_global,
        }

    save_ml_bundle(
        out_dir,
        scorer_name=bundle.scorer_name,
        model=active_model,
        rules_version=bundle.rules_version,
        feature_columns=bundle.feature_columns,
        category_vocab=bundle.category_vocab,
        uses_siamese=bundle.uses_siamese,
        siamese_encoder=getattr(bundle, "_siamese_encoder", None),
        calibrator=calibrator,
        umbral_abstencion_bajo=t_low,
        umbral_n3_informativo=n3_info.get("threshold"),
        version_tag="v2.1.0",
        extra_meta={
            "mode": mode,
            "n3_auto_enabled": False,
            "calibration_source": "calibracion+human_H" if h_rows else "calibracion_oof",
            "n_human_labels": len(h_rows),
            "parent_model_version": bundle.model_version,
            "gates_passed": gates_ok,
            "metrics_snapshot": {"test_z36": m_z36, "test_global": m_global, "cal_oof": cal_metrics},
        },
    )
    return {
        "promoted": True,
        "mode": mode,
        "gates_passed": gates_ok,
        "gate_failures": gate_failures,
        "calibrator_selected": cal_name,
        "n_human_labels": len(h_rows),
        "n3_auto_enabled": False,
        "t_low": t_low,
        "test_z36": m_z36,
        "test_global": m_global,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Recalibración controlada ML v2.1 con gates.")
    parser.add_argument("--base-model", default="models/catboost_v2")
    parser.add_argument("--fixtures", default="tests/fixtures/matching")
    parser.add_argument("--human-labels", default=None)
    parser.add_argument("--out-dir", default="models/catboost_v2.1")
    parser.add_argument("--mode", choices=("recalibrate", "retrain"), default="recalibrate")
    parser.add_argument("--strict-gates", action="store_true")
    args = parser.parse_args(argv)

    res = run_recalibration(
        base_model_dir=Path(args.base_model),
        fixtures_dir=Path(args.fixtures),
        human_labels_path=Path(args.human_labels) if args.human_labels else None,
        out_dir=Path(args.out_dir),
        strict_gates=args.strict_gates,
        mode=args.mode,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))
    if not res.get("promoted") and (args.strict_gates or args.mode == "retrain"):
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
