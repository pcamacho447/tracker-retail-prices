"""Core DuckDB :memory: -> immutable SQLite 3.53 snapshot exporter."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, UTC
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import statistics
import subprocess
from typing import Any
import unicodedata

import duckdb

from pricing_core.images import select_trade_item_images, to_thumb_url
from pricing_core.money import pen_to_cents
from pricing_core.pricing import OfferPricingInput, evaluate_offer_cost
from pricing_core.promos import parse_best_promo_cents
from pricing_core.slugs import assign_unique_slugs
from pricing_core.urls import normalize_tottus_product_url
from serving_exporter.config import ExporterConfig
from serving_exporter.ddl import (
    BASKET_DDL,
    CATALOG_DDL,
    HISTORY_DDL,
    finalize_immutable_db,
    init_build_db,
)
from serving_exporter.gates import QualityGateError, run_quality_gates
from serving_exporter.typesense_sync import sync_typesense

RETAILER_MASK: dict[str, int] = {
    "plazavea": 1,
    "metro": 2,
    "wong": 4,
    "tottus": 8,
}

_AVAIL_RANK: dict[str, int] = {
    "in_stock": 0,
    "listed_unknown": 1,
    "out_of_stock": 2,
}

_HIGH_CONF_MATCH_METHODS: frozenset[str] = frozenset({"N1", "N1b", "H", "gtin"})

_RE_DT_PRECIOS = re.compile(r"^dt=(\d{4}-\d{2}-\d{2})\.parquet$")
_RE_DT_BRONZE = re.compile(r"^dt=(\d{4}-\d{2}-\d{2})$")


@dataclass(frozen=True)
class ExportResult:
    snapshot_id: str
    data_dt: str
    release_dir: Path
    manifest: dict[str, Any]


def _norm_dept_key(raw: str | None) -> str:
    if not raw:
        return ""
    s = unicodedata.normalize("NFKD", raw.strip().lower())
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", s)


def _load_dept_map(config_dir: Path) -> tuple[dict[str, tuple[str, str]], tuple[str, str]]:
    dept_file = config_dir / "search" / "departamentos_pe.json"
    data = json.loads(dept_file.read_text(encoding="utf-8"))
    default_obj = data["default"]
    default_pair = (str(default_obj["slug"]), str(default_obj["label"]))
    mapping: dict[str, tuple[str, str]] = {}
    for entry in data.get("departments", []):
        pair = (str(entry["slug"]), str(entry["label"]))
        for raw_val in entry.get("raw_values", []):
            mapping[_norm_dept_key(str(raw_val))] = pair
    return mapping, default_pair


def _resolve_target_dt(data_dir: Path, explicit_dt: str | None) -> str:
    precios_dir = data_dir / "tablas" / "precios"
    bronze_dir = data_dir / "bronze"
    if not precios_dir.is_dir():
        raise FileNotFoundError(
            f"Missing precios directory: {precios_dir} (pass --data-dir or SERVING_DATA_DIR)"
        )
    if not bronze_dir.is_dir():
        raise FileNotFoundError(
            f"Missing bronze directory: {bronze_dir} (pass --data-dir or SERVING_DATA_DIR)"
        )
    precios_dts = {
        m.group(1)
        for p in precios_dir.glob("dt=*.parquet")
        if (m := _RE_DT_PRECIOS.match(p.name))
    }
    bronze_dts = {
        m.group(1)
        for p in bronze_dir.glob("dt=*")
        if p.is_dir() and (m := _RE_DT_BRONZE.match(p.name)) and any(p.glob("retailer=*/part-*.parquet"))
    }
    if explicit_dt:
        if explicit_dt not in precios_dts:
            raise FileNotFoundError(f"Missing precios parquet for dt={explicit_dt} in {precios_dir}")
        if explicit_dt not in bronze_dts:
            raise FileNotFoundError(f"Missing bronze parquet for dt={explicit_dt} in {bronze_dir}")
        return explicit_dt
    common = sorted(precios_dts & bronze_dts)
    if not common:
        raise FileNotFoundError(f"No common dt found between {precios_dir} and {bronze_dir}")
    return common[-1]


resolve_target_dt = _resolve_target_dt


def _short_git_sha() -> str:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short=7", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        return out or "nogit"
    except Exception:
        return "nogit"


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _atomic_relative_symlink(out_dir: Path, target_rel: str) -> None:
    tmp_link = out_dir / ".current.next"
    if tmp_link.exists() or tmp_link.is_symlink():
        tmp_link.unlink()
    os.symlink(target_rel, tmp_link)
    os.replace(tmp_link, out_dir / "current")


def _prune_old_releases(releases_dir: Path, current_name: str, retention_n: int) -> None:
    if retention_n < 1:
        retention_n = 1
    dirs = sorted([d for d in releases_dir.iterdir() if d.is_dir()], key=lambda d: d.name, reverse=True)
    keep: set[str] = {current_name}
    for d in dirs:
        if len(keep) >= retention_n:
            break
        keep.add(d.name)
    for d in dirs:
        if d.name not in keep:
            shutil.rmtree(d, ignore_errors=True)


def export_snapshot(cfg: ExporterConfig) -> ExportResult:
    """Exports catalog.sqlite, history.sqlite, basket.sqlite, and manifest.json atomically."""
    data_dir = Path(cfg.data_dir)
    out_dir = Path(cfg.out_dir)
    config_dir = Path(cfg.config_dir)
    target_dt = _resolve_target_dt(data_dir, cfg.dt)

    now_utc = datetime.now(UTC)
    base_id = f"{target_dt}T{now_utc.strftime('%H%M%S')}Z-{_short_git_sha()}"
    releases_dir = out_dir / "releases"
    releases_dir.mkdir(parents=True, exist_ok=True)
    snapshot_id = base_id
    seq = 1
    while (releases_dir / snapshot_id).exists():
        snapshot_id = f"{base_id}-{seq}"
        seq += 1
    tmp_dir = out_dir / f".staging-{snapshot_id}"
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir)
    tmp_dir.mkdir(parents=True, exist_ok=True)

    dept_map, dept_default = _load_dept_map(config_dir)

    try:
        con = duckdb.connect(":memory:")
        try:
            precios_glob = sorted(str(p) for p in (data_dir / "tablas" / "precios").glob("dt=*.parquet"))
            prod_glob = sorted(str(p) for p in (data_dir / "tablas" / "productos").glob("*.parquet"))
            bronze_glob = sorted(str(p) for p in (data_dir / "bronze" / f"dt={target_dt}").glob("retailer=*/part-*.parquet"))
            id_dir = data_dir / "tablas" / "identidad"
            fichas_file = data_dir / "tablas" / "fichas" / "fichas.parquet"

            p_list = ", ".join(f"'{p}'" for p in precios_glob)
            pr_list = ", ".join(f"'{p}'" for p in prod_glob)
            br_list = ", ".join(f"'{p}'" for p in bronze_glob)

            con.execute(f"CREATE VIEW precios AS SELECT * FROM read_parquet([{p_list}], hive_partitioning=false, union_by_name=true)")
            con.execute(f"CREATE VIEW productos AS SELECT * FROM read_parquet([{pr_list}], hive_partitioning=false, union_by_name=true)")
            con.execute(f"CREATE VIEW fichas AS SELECT * FROM read_parquet('{fichas_file.as_posix()}')")
            con.execute(f"CREATE VIEW dim_trade_item AS SELECT * FROM read_parquet('{(id_dir / 'dim_trade_item.parquet').as_posix()}')")
            con.execute(f"CREATE VIEW bridge AS SELECT * FROM read_parquet('{(id_dir / 'bridge_sku_trade_item_vigente.parquet').as_posix()}')")

            gtin_file = id_dir / "trade_item_gtin.parquet"
            has_gtin = gtin_file.exists()
            if has_gtin:
                con.execute(f"CREATE VIEW trade_item_gtin AS SELECT * FROM read_parquet('{gtin_file.as_posix()}')")

            cg_file = id_dir / "dim_comparison_group.parquet"
            bcg_file = id_dir / "bridge_trade_item_comparison_group.parquet"
            has_cg = cg_file.exists() and bcg_file.exists()
            if has_cg:
                con.execute(f"CREATE VIEW dim_cg AS SELECT * FROM read_parquet('{cg_file.as_posix()}')")
                con.execute(f"CREATE VIEW bridge_cg AS SELECT * FROM read_parquet('{bcg_file.as_posix()}')")

            con.execute(
                f"""
                CREATE TABLE bronze_latest AS
                SELECT
                    retailer,
                    sku_id,
                    arg_max(image_url, scraped_at) FILTER (WHERE image_url IS NOT NULL AND trim(image_url) <> '') AS image_url,
                    arg_max(availability_status, scraped_at) AS availability_status
                FROM read_parquet([{br_list}], hive_partitioning=false, union_by_name=true)
                GROUP BY retailer, sku_id
                """
            )

            # History date bounds
            bounds_row = con.execute(
                "SELECT CAST(min(dt) AS VARCHAR), CAST(max(dt) AS VARCHAR) FROM precios WHERE NOT coalesce(es_marketplace, false) AND selling_price > 0"
            ).fetchone()
            h_min_dt, h_max_dt = bounds_row if bounds_row is not None else (None, None)

            # 30d audit window on target_dt
            con.execute(
                """
                CREATE TABLE audit_target AS
                WITH win AS (
                    SELECT
                        dt,
                        retailer,
                        sku_id,
                        list_price,
                        selling_price,
                        count(*) OVER w_30d AS n_obs_30d,
                        median(selling_price) OVER w_30d AS mediana_30d,
                        min(selling_price) OVER w_30d AS prev_min_30d,
                        min(list_price) OVER w_prev_7d AS min_list_prev_7d
                    FROM precios
                    WHERE selling_price IS NOT NULL
                      AND selling_price > 0
                      AND NOT coalesce(es_marketplace, false)
                    WINDOW
                        w_30d AS (PARTITION BY retailer, sku_id ORDER BY dt RANGE BETWEEN INTERVAL 30 DAY PRECEDING AND INTERVAL 1 DAY PRECEDING),
                        w_prev_7d AS (PARTITION BY retailer, sku_id ORDER BY dt RANGE BETWEEN INTERVAL 7 DAY PRECEDING AND INTERVAL 1 DAY PRECEDING)
                )
                SELECT
                    retailer,
                    sku_id,
                    n_obs_30d,
                    mediana_30d,
                    prev_min_30d,
                    ROUND((selling_price - mediana_30d) / NULLIF(mediana_30d, 0) * 100.0, 2) AS delta_vs_median_30d_pct,
                    CASE
                        WHEN list_price IS NOT NULL
                             AND list_price > selling_price + 0.005
                             AND n_obs_30d >= 10
                             AND mediana_30d IS NOT NULL
                             AND selling_price >= mediana_30d THEN true
                        WHEN list_price IS NOT NULL
                             AND list_price > selling_price + 0.005
                             AND min_list_prev_7d IS NOT NULL
                             AND min_list_prev_7d > 0
                             AND (list_price - min_list_prev_7d) / NULLIF(min_list_prev_7d, 0) > 0.15 THEN true
                        ELSE false
                    END AS is_fake_discount
                FROM win
                WHERE dt = CAST(? AS DATE)
                """,
                [target_dt],
            )

            # Fetch active own-seller offers for target_dt
            raw_offers = con.execute(
                """
                SELECT
                    br.trade_item_id,
                    p.retailer,
                    p.sku_id,
                    coalesce(pr.raw_name, ti.commercial_description, p.sku_id) AS raw_name,
                    pr.product_url,
                    bl.image_url,
                    p.departamento,
                    p.category_path,
                    coalesce(bl.availability_status, 'listed_unknown') AS availability_status,
                    p.selling_price,
                    p.list_price,
                    p.card_price,
                    p.card_program,
                    p.promociones,
                    CASE
                        WHEN coalesce(f.combo, ti.combo, false) THEN NULL
                        WHEN f.factor_base IS NOT NULL AND f.factor_base > 0 THEN ROUND(p.selling_price / f.factor_base, 4)
                        ELSE NULL
                    END AS unit_price_pen,
                    f.medida_base AS unit_measure,
                    br.match_method,
                    br.confidence_score,
                    au.mediana_30d,
                    au.prev_min_30d,
                    coalesce(au.n_obs_30d, 0) AS n_obs_30d,
                    au.delta_vs_median_30d_pct,
                    coalesce(au.is_fake_discount, false) AS is_fake_discount,
                    coalesce(f.es_fmcg_core, true) AS es_fmcg_core
                FROM precios p
                JOIN bridge br USING (retailer, sku_id)
                JOIN dim_trade_item ti ON ti.trade_item_id = br.trade_item_id
                LEFT JOIN productos pr USING (retailer, sku_id)
                LEFT JOIN fichas f USING (retailer, sku_id)
                LEFT JOIN bronze_latest bl USING (retailer, sku_id)
                LEFT JOIN audit_target au USING (retailer, sku_id)
                WHERE p.dt = CAST(? AS DATE)
                  AND NOT coalesce(p.es_marketplace, false)
                  AND p.selling_price IS NOT NULL
                  AND p.selling_price > 0
                """,
                [target_dt],
            ).fetchall()

            # Pick the most available SKU per (trade_item_id, retailer), then the cheapest.
            dedup_offers: dict[tuple[str, str], tuple[Any, ...]] = {}
            for row in raw_offers:
                key = (str(row[0]), str(row[1]))
                if key not in dedup_offers:
                    dedup_offers[key] = row
                else:
                    prev = dedup_offers[key]
                    curr_rank = (_AVAIL_RANK.get(str(row[8]), 9), float(row[9]), str(row[2]))
                    prev_rank = (_AVAIL_RANK.get(str(prev[8]), 9), float(prev[9]), str(prev[2]))
                    if curr_rank < prev_rank:
                        dedup_offers[key] = row

            # Trade items metadata
            active_ti_ids = sorted({k[0] for k in dedup_offers})
            ti_rows = con.execute(
                """
                SELECT
                    ti.trade_item_id,
                    ti.commercial_description,
                    ti.brand,
                    ti.marca_madre,
                    ti.product_type,
                    ti.variant,
                    ti.estado,
                    coalesce(ti.es_marca_propia, false),
                    coalesce(ti.combo, false),
                    coalesce(ti.al_peso, false),
                    ti.pack_units,
                    ti.contenido_total,
                    ti.contenido_unidad_base
                FROM dim_trade_item ti
                """
            ).fetchall()
            ti_meta_map = {str(r[0]): r for r in ti_rows}

            gtin_map: dict[str, str] = {}
            if has_gtin:
                for tid, gtin in con.execute(
                    "SELECT trade_item_id, min(gtin) FROM trade_item_gtin WHERE NOT coalesce(gtin_interno, false) GROUP BY 1"
                ).fetchall():
                    gtin_map[str(tid)] = str(gtin)

            cg_map: dict[str, str] = {}
            if has_cg:
                for tid, cgid in con.execute(
                    "SELECT trade_item_id, min(comparison_group_id) FROM bridge_cg GROUP BY 1"
                ).fetchall():
                    cg_map[str(tid)] = str(cgid)

            # RLE price change events across full history
            rle_rows = con.execute(
                """
                WITH daily AS (
                    SELECT
                        p.dt,
                        br.trade_item_id,
                        p.retailer,
                        CAST(ROUND(min(p.selling_price) * 100) AS BIGINT) AS sp_cents,
                        CAST(ROUND(arg_min(p.list_price, p.selling_price) * 100) AS BIGINT) AS lp_cents,
                        CAST(ROUND(arg_min(p.card_price, p.selling_price) * 100) AS BIGINT) AS cp_cents
                    FROM precios p
                    JOIN bridge br USING (retailer, sku_id)
                    WHERE NOT coalesce(p.es_marketplace, false)
                      AND p.selling_price IS NOT NULL
                      AND p.selling_price > 0
                    GROUP BY p.dt, br.trade_item_id, p.retailer
                ),
                flagged AS (
                    SELECT
                        *,
                        CASE
                            WHEN lag(sp_cents) OVER w IS DISTINCT FROM sp_cents
                              OR lag(lp_cents) OVER w IS DISTINCT FROM lp_cents
                              OR lag(cp_cents) OVER w IS DISTINCT FROM cp_cents
                              OR lag(dt) OVER w IS NULL
                            THEN 1 ELSE 0
                        END AS is_new
                    FROM daily
                    WINDOW w AS (PARTITION BY trade_item_id, retailer ORDER BY dt)
                ),
                grouped AS (
                    SELECT *, SUM(is_new) OVER (PARTITION BY trade_item_id, retailer ORDER BY dt) AS grp
                    FROM flagged
                )
                SELECT
                    trade_item_id,
                    retailer,
                    CAST(min(dt) AS VARCHAR) AS valid_from,
                    CAST(max(dt) AS VARCHAR) AS valid_to,
                    any_value(sp_cents) AS sp_cents,
                    any_value(lp_cents) AS lp_cents,
                    any_value(cp_cents) AS cp_cents
                FROM grouped
                GROUP BY trade_item_id, retailer, grp
                ORDER BY trade_item_id, retailer, valid_from
                """
            ).fetchall()

            # Comparison groups & items
            cg_raw: list[tuple[Any, ...]] = []
            if has_cg:
                # Build comparison_groups from active offers
                cg_raw = con.execute(
                    """
                    WITH active AS (
                        SELECT
                            bcg.comparison_group_id,
                            cg.group_code,
                            cg.category_id,
                            cg.group_description,
                            cg.comparison_unit,
                            br.trade_item_id,
                            ti.brand,
                            coalesce(ti.commercial_description, pr.raw_name, p.sku_id) AS canonical_name,
                            p.retailer,
                            p.selling_price,
                            bl.image_url,
                            coalesce(bl.availability_status, 'listed_unknown') AS availability_status,
                            CASE
                                WHEN coalesce(f.combo, ti.combo, false) THEN NULL
                                WHEN f.factor_base IS NOT NULL AND f.factor_base > 0 THEN ROUND(p.selling_price / f.factor_base, 4)
                                ELSE NULL
                            END AS unit_price_pen,
                            p.sku_id
                        FROM precios p
                        JOIN bridge br USING (retailer, sku_id)
                        JOIN dim_trade_item ti ON ti.trade_item_id = br.trade_item_id
                        JOIN bridge_cg bcg ON bcg.trade_item_id = br.trade_item_id
                        JOIN dim_cg cg ON cg.comparison_group_id = bcg.comparison_group_id
                        LEFT JOIN productos pr USING (retailer, sku_id)
                        LEFT JOIN fichas f USING (retailer, sku_id)
                        LEFT JOIN bronze_latest bl USING (retailer, sku_id)
                        WHERE p.dt = CAST(? AS DATE)
                          AND NOT coalesce(p.es_marketplace, false)
                          AND p.selling_price > 0
                    )
                    SELECT * EXCLUDE (sku_id)
                    FROM active
                    WHERE unit_price_pen > 0 AND availability_status <> 'out_of_stock'
                      AND ROUND(selling_price * 100) > 0
                    QUALIFY row_number() OVER (
                        PARTITION BY comparison_group_id, trade_item_id, retailer
                        ORDER BY (availability_status = 'in_stock') DESC, selling_price, sku_id,
                                 unit_price_pen, canonical_name, image_url
                    ) = 1
                    """,
                    [target_dt],
                ).fetchall()

        finally:
            con.close()

        # Group offers by trade_item_id and sanitize prices before G6
        offers_by_ti: dict[str, list[dict[str, Any]]] = {}
        sanitized_card_prices = 0
        sanitized_promos = 0
        sanitized_list_prices = 0
        fake_discounts_filtered = 0
        offers_by_retailer: Counter[str] = Counter()

        for row in dedup_offers.values():
            (
                tid, retailer, sku_id, raw_name, product_url, image_url,
                raw_dept, cat_path, avail, sp_pen, lp_pen, cp_pen, card_prog,
                promos_raw, unit_price_pen, unit_measure, match_method, match_conf,
                med_30d_pen, prev_min_30d_pen, n_obs_30d, delta_30d_pct, is_fake, es_fmcg_core,
            ) = row

            tid = str(tid)
            retailer = str(retailer)
            offers_by_retailer[retailer] += 1
            if is_fake:
                fake_discounts_filtered += 1

            sp_cents = pen_to_cents(sp_pen)
            if sp_cents is None or sp_cents <= 0:
                continue

            lp_cents = pen_to_cents(lp_pen)
            if lp_cents is not None and lp_cents <= 0:
                lp_cents = None
                sanitized_list_prices += 1

            cp_cents = pen_to_cents(cp_pen)
            if cp_cents is not None and (cp_cents <= 0 or cp_cents >= sp_cents):
                cp_cents = None
                card_prog = None
                sanitized_card_prices += 1

            promo_labels = list(promos_raw) if promos_raw else []
            parsed_promo = parse_best_promo_cents(promo_labels, sp_cents)
            if promo_labels and parsed_promo is not None:
                if (
                    parsed_promo.min_qty < 2
                    or parsed_promo.combo_total_cents <= 0
                    or parsed_promo.effective_unit_cents <= 0
                    or parsed_promo.effective_unit_cents >= sp_cents
                ):
                    parsed_promo = None
                    sanitized_promos += 1

            med_cents = pen_to_cents(med_30d_pen)
            prev_min_cents = pen_to_cents(prev_min_30d_pen)
            norm_product_url = (
                normalize_tottus_product_url(str(product_url) if product_url else None, str(sku_id))
                if retailer == "tottus"
                else (str(product_url) if product_url else None)
            )
            offer_dict = {
                "trade_item_id": tid,
                "retailer": retailer,
                "sku_id": str(sku_id),
                "raw_name": str(raw_name),
                "product_url": norm_product_url,
                "image_url": str(image_url).strip() if image_url and str(image_url).strip() else None,
                "image_thumb_url": to_thumb_url(image_url),
                "raw_department": str(raw_dept) if raw_dept else None,
                "category_path": str(cat_path) if cat_path else None,
                "availability_status": str(avail),
                "selling_price_cents": sp_cents,
                "list_price_cents": lp_cents,
                "card_price_cents": cp_cents,
                "card_program": str(card_prog) if cp_cents is not None and card_prog else None,
                "promo_type": parsed_promo.promo_type if parsed_promo else None,
                "promo_min_qty": parsed_promo.min_qty if parsed_promo else None,
                "promo_combo_total_cents": parsed_promo.combo_total_cents if parsed_promo else None,
                "promo_effective_unit_cents": parsed_promo.effective_unit_cents if parsed_promo else None,
                "promo_raw_labels_json": json.dumps(promo_labels, ensure_ascii=False),
                "unit_price_pen": float(unit_price_pen) if unit_price_pen is not None else None,
                "unit_measure": str(unit_measure) if unit_measure else None,
                "match_method": str(match_method) if match_method else None,
                "match_confidence": float(match_conf) if match_conf is not None else None,
                "median_30d_cents": med_cents,
                "prev_min_30d_cents": prev_min_cents,
                "n_obs_30d": int(n_obs_30d or 0),
                "delta_vs_median_30d_pct": float(delta_30d_pct) if delta_30d_pct is not None else None,
                "is_fake_discount": 1 if is_fake else 0,
                "es_fmcg_core": 1 if es_fmcg_core else 0,
            }
            offers_by_ti.setdefault(tid, []).append(offer_dict)

        # Guardrail: isolate suspect non-N1 offers with extreme price divergence (>= 2.0x vs N1 median, or >= 2.2x without N1)
        isolated_remap: dict[tuple[str, str], str] = {}
        isolated_samples: list[dict[str, Any]] = []
        for tid, offs in list(offers_by_ti.items()):
            if len(offs) < 2:
                continue
            anchors = [o for o in offs if (o["match_method"] or "") in _HIGH_CONF_MATCH_METHODS]
            if anchors:
                ref_cents = float(statistics.median(o["selling_price_cents"] for o in anchors))
                threshold = 2.0
                candidates = [o for o in offs if (o["match_method"] or "") not in _HIGH_CONF_MATCH_METHODS]
            else:
                ref_cents = float(statistics.median(o["selling_price_cents"] for o in offs))
                threshold = 2.2
                candidates = list(offs)

            if ref_cents <= 0 or not candidates:
                continue

            to_isolate: list[tuple[dict[str, Any], float]] = []
            for o in candidates:
                sp_c = float(o["selling_price_cents"])
                ratio = max(sp_c / ref_cents, ref_cents / sp_c)
                if ratio >= threshold:
                    to_isolate.append((o, ratio))

            if not to_isolate:
                continue

            # Keep at least 1 offer on the original trade_item_id when no high-conf anchor exists
            if not anchors and len(to_isolate) >= len(offs):
                to_isolate.sort(key=lambda pair: pair[1], reverse=True)
                to_isolate = to_isolate[: len(offs) - 1]

            isolated_retailers = {o["retailer"] for o, _ in to_isolate}
            offers_by_ti[tid] = [o for o in offs if o["retailer"] not in isolated_retailers]

            orig_meta = ti_meta_map.get(tid)
            for o, ratio in to_isolate:
                new_tid = f"{tid}:unmatched:{o['retailer']}:{o['sku_id']}"
                o["trade_item_id"] = new_tid
                offers_by_ti[new_tid] = [o]
                isolated_remap[(tid, o["retailer"])] = new_tid
                if orig_meta is not None:
                    ti_meta_map[new_tid] = (
                        new_tid,
                        o["raw_name"],
                        orig_meta[2],
                        orig_meta[3],
                        orig_meta[4],
                        orig_meta[5],
                        "aislado_n2",
                        orig_meta[7],
                        orig_meta[8],
                        orig_meta[9],
                        orig_meta[10],
                        orig_meta[11],
                        orig_meta[12],
                    )
                isolated_samples.append(
                    {
                        "original_trade_item_id": tid,
                        "isolated_trade_item_id": new_tid,
                        "retailer": o["retailer"],
                        "sku_id": o["sku_id"],
                        "match_method": o["match_method"],
                        "raw_name": o["raw_name"],
                        "selling_price_cents": o["selling_price_cents"],
                        "anchor_median_cents": round(ref_cents),
                        "ratio": round(ratio, 2),
                    }
                )

        if isolated_remap:
            rle_rows = [
                (isolated_remap.get((str(r[0]), str(r[1])), str(r[0])), r[1], r[2], r[3], r[4], r[5], r[6])
                for r in rle_rows
            ]

        # Rank group members after excluding offers detached by the price-divergence guardrail.
        active_ti_ids = sorted(tid for tid, offs in offers_by_ti.items() if offs)
        by_cg: dict[str, list[tuple[Any, ...]]] = {}
        for row in cg_raw:
            _, _, _, _, _, tid, _, _, retailer, *_ = row
            if tid in offers_by_ti and (tid, retailer) not in isolated_remap:
                by_cg.setdefault(str(row[0]), []).append(row)
        cg_rows: list[tuple[Any, ...]] = []
        cg_item_rows: list[tuple[Any, ...]] = []
        for cgid, items in sorted(by_cg.items()):
            _, code, category, description, unit, *_ = items[0]
            sorted_items = sorted(items, key=lambda row: (float(row[12]), str(row[5]), str(row[8])))
            min_unit_price = float(sorted_items[0][12])
            cg_rows.append(
                (
                    cgid, str(code), str(category), str(description), str(unit),
                    len({row[5] for row in items}), len({row[8] for row in items}), min_unit_price,
                )
            )
            for rank, row in enumerate(sorted_items, start=1):
                _, _, _, _, _, tid, brand, name, retailer, price, image, availability, unit_price = row
                gap = round((unit_price - min_unit_price) / min_unit_price * 100.0, 2)
                cg_item_rows.append(
                    (
                        cgid, rank, tid, retailer, brand, name, to_thumb_url(image),
                        pen_to_cents(price), unit_price, gap, availability,
                    )
                )

        slug_inputs = [
            (tid, str(ti_meta_map[tid][1]) if tid in ti_meta_map else tid)
            for tid in active_ti_ids
        ]
        slug_map = assign_unique_slugs(slug_inputs)

        # Build SQLite databases
        catalog_path = tmp_dir / "catalog.sqlite"
        history_path = tmp_dir / "history.sqlite"
        basket_path = tmp_dir / "basket.sqlite"

        cat_con = sqlite3.connect(catalog_path)
        hist_con = sqlite3.connect(history_path)
        bask_con = sqlite3.connect(basket_path)

        comparable_2plus = 0
        audited_deals_count = 0

        try:
            init_build_db(cat_con, CATALOG_DDL)
            init_build_db(hist_con, HISTORY_DDL)
            init_build_db(bask_con, BASKET_DDL)

            meta_rows = [
                ("snapshot_id", snapshot_id),
                ("data_dt", target_dt),
                ("history_min_dt", str(h_min_dt or target_dt)),
                ("history_max_dt", str(h_max_dt or target_dt)),
            ]
            cat_con.executemany("INSERT INTO snapshot_meta (key, value) VALUES (?, ?)", meta_rows)
            hist_con.executemany("INSERT INTO snapshot_meta (key, value) VALUES (?, ?)", meta_rows)
            bask_con.executemany("INSERT INTO snapshot_meta (key, value) VALUES (?, ?)", meta_rows)

            ti_insert: list[tuple[Any, ...]] = []
            offer_insert: list[tuple[Any, ...]] = []
            deal_insert: list[tuple[Any, ...]] = []
            bask_item_insert: list[tuple[Any, ...]] = []
            bask_offer_insert: list[tuple[Any, ...]] = []

            for tid in active_ti_ids:
                offs = offers_by_ti[tid]
                meta = ti_meta_map[tid]
                canonical_name = str(meta[1] or offs[0]["raw_name"])
                slug = slug_map[tid]

                # Department consensus
                dept_counts = Counter(
                    dept_map.get(_norm_dept_key(o["raw_department"]), dept_default)
                    for o in offs
                )
                dept_slug, dept_label = dept_counts.most_common(1)[0][0]

                primary_img, primary_thumb, fallback_thumbs = select_trade_item_images(
                    [(o["retailer"], o["image_url"]) for o in offs]
                )
                n_retailers = len(offs)
                if n_retailers >= 2:
                    comparable_2plus += 1
                mask = sum(RETAILER_MASK.get(o["retailer"], 0) for o in offs)
                min_sp = min(o["selling_price_cents"] for o in offs)
                max_sp = max(o["selling_price_cents"] for o in offs)
                spread_pct = round((max_sp - min_sp) / min_sp * 100.0, 2) if min_sp > 0 else 0.0

                eff_candidates: list[int] = []
                for o in offs:
                    cards = {o["card_program"]} if o["card_program"] else frozenset()
                    ev = evaluate_offer_cost(
                        OfferPricingInput(
                            selling_price_cents=o["selling_price_cents"],
                            card_price_cents=o["card_price_cents"],
                            card_program=o["card_program"],
                            promo_type=o["promo_type"],
                            promo_min_qty=o["promo_min_qty"],
                            promo_combo_total_cents=o["promo_combo_total_cents"],
                        ),
                        qty=1,
                        cards_held=cards,
                    )
                    eff_candidates.append(ev.unit_effective_cents)
                    if o["promo_effective_unit_cents"] is not None:
                        eff_candidates.append(o["promo_effective_unit_cents"])
                min_eff = min(eff_candidates)

                has_card = 1 if any(o["card_price_cents"] is not None for o in offs) else 0
                has_promo = 1 if any(o["promo_type"] is not None for o in offs) else 0
                card_programs = sorted({o["card_program"] for o in offs if o["card_program"] is not None})
                has_fake_discount = int(any(o["is_fake_discount"] for o in offs))

                valid_meds = [
                    o["median_30d_cents"]
                    for o in offs
                    if o["n_obs_30d"] >= 7 and o["median_30d_cents"] is not None and o["median_30d_cents"] > 0
                ]
                market_med_cents = min(valid_meds) if valid_meds else None

                real_drops: list[float] = []
                for o in offs:
                    own_med = o["median_30d_cents"]
                    ref_c = min(own_med, market_med_cents) if (own_med is not None and market_med_cents is not None) else own_med
                    if not o["is_fake_discount"] and o["n_obs_30d"] >= 7 and ref_c is not None and ref_c > 0:
                        honest_drop = round((o["selling_price_cents"] - ref_c) / ref_c * 100.0, 2)
                        if honest_drop <= -5.0 and ref_c > o["selling_price_cents"]:
                            real_drops.append(honest_drop)

                has_real_drop = 1 if real_drops else 0
                best_drop_pct = min(real_drops) if real_drops else None
                es_fmcg_core = 1 if any(o["es_fmcg_core"] == 1 for o in offs) else 0
                medida_base = next((o["unit_measure"] for o in offs if o["unit_measure"]), None)
                cg_id = cg_map.get(tid)

                ti_insert.append(
                    (
                        tid, slug, canonical_name, meta[2], meta[3], meta[4], meta[5], str(meta[6]),
                        dept_slug, dept_label, es_fmcg_core, 1 if meta[7] else 0,
                        1 if meta[8] else 0, 1 if meta[9] else 0, meta[10], meta[11], meta[12],
                        medida_base, gtin_map.get(tid), primary_img, primary_thumb,
                        json.dumps(fallback_thumbs, ensure_ascii=False),
                        n_retailers, mask, min_sp, max_sp, min_eff, spread_pct,
                        has_card, has_promo, has_real_drop, best_drop_pct, cg_id,
                        json.dumps(card_programs, ensure_ascii=False), has_fake_discount,
                    )
                )
                bask_item_insert.append(
                    (tid, slug, canonical_name, meta[2], primary_thumb, cg_id, n_retailers)
                )

                for o in offs:
                    offer_insert.append(
                        (
                            o["trade_item_id"], o["retailer"], o["sku_id"], o["raw_name"],
                            o["product_url"], o["image_url"], o["image_thumb_url"],
                            o["raw_department"], o["category_path"], o["availability_status"],
                            o["selling_price_cents"], o["list_price_cents"], o["card_price_cents"],
                            o["card_program"], o["promo_type"], o["promo_min_qty"],
                            o["promo_combo_total_cents"], o["promo_effective_unit_cents"],
                            o["promo_raw_labels_json"], o["unit_price_pen"], o["unit_measure"],
                            o["match_method"], o["match_confidence"], o["median_30d_cents"],
                            o["prev_min_30d_cents"], o["n_obs_30d"], o["delta_vs_median_30d_pct"], o["is_fake_discount"],
                        )
                    )
                    if o["availability_status"] != "out_of_stock":
                        bask_offer_insert.append(
                            (
                                o["trade_item_id"], o["retailer"], o["sku_id"],
                                o["availability_status"], o["selling_price_cents"],
                                o["card_price_cents"], o["card_program"],
                                o["promo_type"], o["promo_min_qty"],
                                o["promo_combo_total_cents"], o["promo_effective_unit_cents"],
                            )
                        )
                    own_med = o["median_30d_cents"]
                    ref_c = min(own_med, market_med_cents) if (own_med is not None and market_med_cents is not None) else own_med
                    honest_drop = (
                        round((o["selling_price_cents"] - ref_c) / ref_c * 100.0, 2)
                        if ref_c is not None and ref_c > 0
                        else None
                    )
                    if (
                        not o["is_fake_discount"]
                        and o["n_obs_30d"] >= 7
                        and ref_c is not None
                        and honest_drop is not None
                        and honest_drop <= -5.0
                        and ref_c > o["selling_price_cents"]
                    ):
                        audited_deals_count += 1
                        is_new_low = (
                            o["prev_min_30d_cents"] is not None
                            and o["selling_price_cents"] < o["prev_min_30d_cents"]
                        )
                        deal_tier = "new_low" if is_new_low else "return_to_promo"
                        deal_insert.append(
                            (
                                tid, o["retailer"], o["sku_id"], canonical_name, meta[2],
                                dept_slug, o["image_thumb_url"] or primary_thumb,
                                o["availability_status"], es_fmcg_core, n_retailers,
                                o["selling_price_cents"], o["list_price_cents"],
                                o["card_price_cents"], o["card_program"],
                                ref_c, o["prev_min_30d_cents"], market_med_cents, ref_c,
                                o["n_obs_30d"],
                                honest_drop,
                                ref_c - o["selling_price_cents"],
                                1 if o["selling_price_cents"] == min_sp else 0,
                                1 if is_new_low else 0,
                                deal_tier,
                            )
                        )

            cat_con.executemany(
                f"INSERT INTO trade_items VALUES ({','.join('?' * 35)})",
                ti_insert,
            )
            cat_con.executemany(
                f"INSERT INTO offers VALUES ({','.join('?' * 28)})",
                offer_insert,
            )
            if deal_insert:
                cat_con.executemany(
                    f"INSERT INTO audited_deals VALUES ({','.join('?' * 24)})",
                    deal_insert,
                )
            if cg_rows:
                cat_con.executemany(
                    "INSERT INTO comparison_groups VALUES (?,?,?,?,?,?,?,?)",
                    cg_rows,
                )
            if cg_item_rows:
                cat_con.executemany(
                    "INSERT INTO comparison_group_items VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    cg_item_rows,
                )

            hist_con.executemany(
                "INSERT INTO price_change_events VALUES (?,?,?,?,?,?,?)",
                rle_rows,
            )
            bask_con.executemany(
                "INSERT INTO basket_items VALUES (?,?,?,?,?,?,?)",
                bask_item_insert,
            )
            bask_con.executemany(
                "INSERT INTO basket_offers VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                bask_offer_insert,
            )

            finalize_immutable_db(cat_con)
            finalize_immutable_db(hist_con)
            finalize_immutable_db(bask_con)
        finally:
            cat_con.close()
            hist_con.close()
            bask_con.close()

        manifest: dict[str, Any] = {
            "schema_version": 1,
            "snapshot_id": snapshot_id,
            "data_dt": target_dt,
            "generated_at_utc": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "history_min_dt": str(h_min_dt or target_dt),
            "history_max_dt": str(h_max_dt or target_dt),
            "artifacts": {
                name: {
                    "sha256": _sha256_file(tmp_dir / name),
                    "bytes": (tmp_dir / name).stat().st_size,
                }
                for name in ("catalog.sqlite", "history.sqlite", "basket.sqlite")
            },
            "sanitization": {
                "sanitized_card_prices": sanitized_card_prices,
                "sanitized_promos": sanitized_promos,
                "sanitized_list_prices": sanitized_list_prices,
                "isolated_suspect_n2_offers": len(isolated_remap),
                "isolated_suspect_n2_samples": isolated_samples[:25],
            },
            "counts": {
                "trade_items": len(active_ti_ids),
                "comparable_2plus": comparable_2plus,
                "offers_by_retailer": dict(sorted(offers_by_retailer.items())),
                "audited_deals_5pct": audited_deals_count,
                "fake_discounts_filtered": fake_discounts_filtered,
                "comparison_groups": len(cg_rows),
                "history_rle_events": len(rle_rows),
            },
            "typesense": None,
            "quality_gates": {"passed": False, "checks": []},
        }

        prev_manifest = out_dir / "current" / "manifest.json"
        checks = run_quality_gates(
            tmp_dir,
            manifest,
            gates_cfg=cfg.gates,
            prev_manifest_path=prev_manifest if prev_manifest.exists() else None,
        )
        all_passed = all(c.passed for c in checks)
        manifest["quality_gates"] = {
            "passed": all_passed,
            "checks": [{"name": c.name, "passed": c.passed, "detail": c.detail} for c in checks],
        }
        if not all_passed:
            failed = [f"{c.name} ({c.detail})" for c in checks if not c.passed]
            raise QualityGateError("Quality gates failed: " + "; ".join(failed))

        if not cfg.skip_typesense:
            manifest["typesense"] = sync_typesense(
                catalog_path,
                config_dir / "search" / "sinonimos_pe.json",
                typesense_url=cfg.typesense_url,
                api_key=cfg.typesense_api_key,
                snapshot_id=snapshot_id,
            )

        (tmp_dir / "manifest.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

        final_release_dir = releases_dir / snapshot_id
        os.replace(tmp_dir, final_release_dir)
        _atomic_relative_symlink(out_dir, f"releases/{snapshot_id}")
        _prune_old_releases(releases_dir, snapshot_id, cfg.retention_n)

        return ExportResult(
            snapshot_id=snapshot_id,
            data_dt=target_dt,
            release_dir=final_release_dir,
            manifest=manifest,
        )
    except Exception:
        if tmp_dir.exists():
            shutil.rmtree(tmp_dir, ignore_errors=True)
        raise
