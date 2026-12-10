"""Asistente CLI para preparar, capturar y evaluar la verificación web (Pilar 2)."""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
from typing import Any

import duckdb

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from analisis.auditoria_extraccion_lib import (
    REVIEW_COLUMNS,
    sample_control_skus,
    wilson_ci,
)

LIMA_TZ = timezone(timedelta(hours=-5))
VALID_WEB_STATUSES = (
    "SI",
    "SI_TARJETA_DISTINTA",
    "NO_ERROR_EXTRACCION",
    "NO_CARD_PRICE_CONFUSION",
    "NO_CAMBIO_INTRADIA",
    "NO_DISPONIBLE_404",
    "BLOQUEADO_ANTIBOT",
    "NO_APLICABLE_MATCHING",
)
VALID_MATCHING_VERDICTS = ("", "MISMO_PRODUCTO", "FP_PACK", "FP_VARIANTE", "ERROR_CATALOGO")
WEB_COLUMNS = list(REVIEW_COLUMNS) + [
    "dt_ref",
    "verificado_at",
    "precio_web_normal",
    "precio_web_tarjeta",
    "veredicto_matching",
    "es_prioritario_brecha",
]


def evaluate_web_verification(
    csv_path: Path,
    *,
    retailer_weights: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Evalúa el CSV de verificación web y emite IC Wilson 95% y veredicto Go/No-Go."""
    with Path(csv_path).open("r", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))

    control_rows = [r for r in rows if r.get("prioridad") == "CONTROL"]
    brecha_rows = [r for r in rows if "BRECHA_MISMO_PRODUCTO" in (r.get("categoria_alerta") or "")]

    n_eval = 0
    n_ok = 0
    n_defects = 0
    n_card_conf = 0
    n_excluded = 0
    by_ret: dict[str, dict[str, int]] = {}

    for r in control_rows:
        ret = r.get("retailer", "unknown")
        st = (r.get("coincide_web") or "").strip().upper()
        if not st:
            continue
        if st not in VALID_WEB_STATUSES:
            raise ValueError(f"Estado coincide_web inválido: {st!r}")
        slot = by_ret.setdefault(ret, {"eval": 0, "ok": 0, "defects": 0, "excluded": 0})
        if st in ("SI", "SI_TARJETA_DISTINTA"):
            n_eval += 1
            n_ok += 1
            slot["eval"] += 1
            slot["ok"] += 1
        elif st in ("NO_ERROR_EXTRACCION", "NO_CARD_PRICE_CONFUSION"):
            n_eval += 1
            n_defects += 1
            if st == "NO_CARD_PRICE_CONFUSION":
                n_card_conf += 1
            slot["eval"] += 1
            slot["defects"] += 1
        else:
            n_excluded += 1
            slot["excluded"] += 1

    ci_low, ci_high = wilson_ci(n_ok, n_eval) if n_eval > 0 else (0.0, 0.0)
    ci_cons_low, ci_cons_high = wilson_ci(n_ok, len(control_rows)) if control_rows else (0.0, 0.0)

    weights = retailer_weights or {"wong": 0.3656, "metro": 0.2818, "plazavea": 0.2235, "tottus": 0.1291}
    p_strat = None
    if by_ret and all(s["eval"] > 0 for s in by_ret.values()):
        p_strat = round(
            sum(weights.get(ret, 0.0) * (s["ok"] / s["eval"]) for ret, s in by_ret.items()),
            4,
        )

    max_ret_defects = max((s["defects"] for s in by_ret.values()), default=0)
    min_ret_eval = min((s["eval"] for s in by_ret.values()), default=0)
    if n_eval < 36 or min_ret_eval < 9 or len(by_ret) < 4:
        verdict = "INCOMPLETO"
    elif n_defects <= 1 and max_ret_defects <= 1 and n_card_conf < 2:
        verdict = "GO"
    else:
        verdict = "NO_GO"

    return {
        "control": {
            "n_total": len(control_rows),
            "n_evaluables": n_eval,
            "n_coincide": n_ok,
            "n_defectos_reales": n_defects,
            "n_excluidos": n_excluded,
            "tasa_coincidencia": round(n_ok / n_eval, 4) if n_eval else 0.0,
            "wilson_ci_95_low": round(ci_low, 4),
            "wilson_ci_95_high": round(ci_high, 4),
            "wilson_conservador_low": round(ci_cons_low, 4),
            "wilson_conservador_high": round(ci_cons_high, 4),
            "tasa_post_estratificada": p_strat,
            "por_retailer": by_ret,
        },
        "brechas": {
            "n_filas": len(brecha_rows),
            "veredictos_matching": {
                v: sum(1 for r in brecha_rows if (r.get("veredicto_matching") or "").strip() == v)
                for v in VALID_MATCHING_VERDICTS
                if v
            },
        },
        "veredicto_ingestor": verdict,
    }


def cmd_prepare(db_path: Path, dt: str, out_csv: Path, bridge_from: str | None = None) -> int:
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        seed = int(dt.replace("-", ""))
        ctrl = sample_control_skus(con, target_dt=dt, exclude_keys=set(), per_retailer=10, seed=seed)
        brecha_q = con.execute(
            """
            SELECT mp.trade_item_id, mp.precio_min, mp.precio_max,
                   ROUND(mp.precio_max / NULLIF(mp.precio_min, 0), 2) AS ratio,
                   b.retailer, b.sku_id, pr.raw_name, p.departamento,
                   p.list_price, p.selling_price, p.card_price,
                   pu.precio_por_unidad_base, pu.medida_base, pu.factor_base,
                   pr.unit_multiplier, pr.product_url
            FROM mismo_producto mp
            JOIN bridge_sku_trade_item b USING (trade_item_id)
            JOIN precios p ON p.dt = mp.dt AND p.retailer = b.retailer AND p.sku_id = b.sku_id
            JOIN productos pr ON pr.retailer = b.retailer AND pr.sku_id = b.sku_id
            LEFT JOIN precio_unitario pu ON pu.dt = mp.dt AND pu.retailer = b.retailer AND pu.sku_id = b.sku_id
            WHERE mp.dt = CAST(? AS DATE)
              AND NOT coalesce(p.es_marketplace, false)
              AND mp.precio_min > 0
              AND mp.precio_max / mp.precio_min > 2.0
            ORDER BY ratio DESC, mp.trade_item_id, p.selling_price
            """,
            [dt],
        ).fetchall()

        out_rows: list[dict[str, Any]] = []
        for r in brecha_q:
            out_rows.append({
                "prioridad": "P1",
                "categoria_alerta": "BRECHA_MISMO_PRODUCTO",
                "retailer": r[4],
                "canal": "propio",
                "sku_id": r[5],
                "raw_name": r[6],
                "departamento": r[7],
                "list_price": r[8],
                "selling_price": r[9],
                "card_price": r[10],
                "precio_unitario": r[11],
                "medida_base": r[12],
                "factor_base": r[13],
                "unit_multiplier": r[14],
                "causa_probable": f"brecha_{r[3]}x en {r[0]} (min={r[1]} vs max={r[2]})",
                "product_url": r[15],
                "precio_web_observado": "",
                "coincide_web": "",
                "comentario": "",
                "dt_ref": dt,
                "verificado_at": "",
                "precio_web_normal": "",
                "precio_web_tarjeta": "",
                "veredicto_matching": "",
                "es_prioritario_brecha": "SI",
            })

        for c in ctrl:
            out_rows.append({
                "prioridad": c.prioridad,
                "categoria_alerta": c.categoria_alerta,
                "retailer": c.retailer,
                "canal": c.canal,
                "sku_id": c.sku_id,
                "raw_name": c.raw_name,
                "departamento": c.departamento,
                "list_price": c.list_price,
                "selling_price": c.selling_price,
                "card_price": c.card_price,
                "precio_unitario": c.precio_unitario,
                "medida_base": c.medida_base,
                "factor_base": c.factor_base,
                "unit_multiplier": c.unit_multiplier,
                "causa_probable": c.causa_probable,
                "product_url": c.product_url,
                "precio_web_observado": "",
                "coincide_web": "",
                "comentario": "",
                "dt_ref": dt,
                "verificado_at": "",
                "precio_web_normal": "",
                "precio_web_tarjeta": "",
                "veredicto_matching": "",
                "es_prioritario_brecha": "NO",
            })
    finally:
        con.close()

    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=WEB_COLUMNS)
        writer.writeheader()
        for row in out_rows:
            writer.writerow({col: ("" if row.get(col) is None else row.get(col)) for col in WEB_COLUMNS})

    print(f"Plantilla generada: {out_csv} ({len(out_rows)} filas: {len(ctrl)} CONTROL + {len(brecha_q)} BRECHA)")
    return 0


def cmd_capture(csv_path: Path) -> int:
    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))

    order = {"metro": 0, "wong": 1, "plazavea": 2, "tottus": 3}
    pending = [i for i, r in enumerate(rows) if not (r.get("coincide_web") or "").strip()]
    pending.sort(key=lambda i: (0 if rows[i]["prioridad"] == "CONTROL" else 1, order.get(rows[i]["retailer"], 9)))
    print(f"Filas pendientes de captura: {len(pending)} / {len(rows)}")

    for idx in pending:
        r = rows[idx]
        print(f"\n[{r['prioridad']}] {r['retailer']} | {r['sku_id']} | {r['raw_name']}")
        print(f"  selling={r['selling_price']} | list={r['list_price']} | card={r['card_price']}")
        print(f"  URL: {r['product_url']}")
        st = input(f"  coincide_web {VALID_WEB_STATUSES} (Enter=saltar, q=salir): ").strip().upper()
        if st == "Q":
            break
        if not st:
            continue
        if st not in VALID_WEB_STATUSES:
            print(f"  Estado inválido: {st}")
            continue
        p_norm = input("  precio_web_normal: ").strip()
        p_tarj = input("  precio_web_tarjeta (opcional): ").strip()
        comm = input("  comentario (opcional): ").strip()
        r["coincide_web"] = st
        r["precio_web_normal"] = p_norm
        r["precio_web_observado"] = p_norm
        r["precio_web_tarjeta"] = p_tarj
        r["comentario"] = comm
        r["verificado_at"] = datetime.now(LIMA_TZ).isoformat()

        tmp = csv_path.with_suffix(".csv.tmp")
        with tmp.open("w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=WEB_COLUMNS)
            w.writeheader()
            w.writerows(rows)
        tmp.replace(csv_path)
    return 0


def cmd_report(csv_path: Path, out_json: Path | None = None) -> int:
    res = evaluate_web_verification(csv_path)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    if out_json is not None:
        out_json.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verificación web semi-asistida (Pilar 2).")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_prep = sub.add_parser("prepare")
    p_prep.add_argument("--db", type=Path, default=Path("data/historial.duckdb"))
    p_prep.add_argument("--dt", required=True)
    p_prep.add_argument("--out-csv", type=Path, required=True)
    p_prep.add_argument("--bridge-from", default=None)

    p_cap = sub.add_parser("capture")
    p_cap.add_argument("--csv", type=Path, required=True)

    p_rep = sub.add_parser("report")
    p_rep.add_argument("--csv", type=Path, required=True)
    p_rep.add_argument("--out-json", type=Path, default=None)

    args = parser.parse_args(argv)
    if args.cmd == "prepare":
        return cmd_prepare(args.db, args.dt, args.out_csv, args.bridge_from)
    if args.cmd == "capture":
        return cmd_capture(args.csv)
    return cmd_report(args.csv, args.out_json)


if __name__ == "__main__":
    raise SystemExit(main())
