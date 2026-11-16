from __future__ import annotations

import json
import os
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

RAW_RETENTION_DAYS: int = 7
VTEX_RETAILERS: frozenset[str] = frozenset({"plazavea", "metro", "wong"})

_PERIOD_RE = re.compile(r"^(\d{4})-(\d{2})_(\d{4})-(\d{2})$")
_VALID_START_MONTHS = (1, 3, 5, 7, 9, 11)

PRECIOS_SCHEMA: pa.Schema = pa.schema([
    pa.field("dt", pa.date32()),
    pa.field("retailer", pa.string()),
    pa.field("sku_id", pa.string()),
    pa.field("seller_name", pa.string()),
    pa.field("category_path", pa.string()),
    pa.field("list_price", pa.float64()),
    pa.field("selling_price", pa.float64()),
    pa.field("card_price", pa.float64()),
    pa.field("card_program", pa.string()),
    pa.field("promociones", pa.list_(pa.string())),
])

PRODUCTOS_SCHEMA: pa.Schema = pa.schema([
    pa.field("retailer", pa.string()),
    pa.field("sku_id", pa.string()),
    pa.field("product_id", pa.string()),
    pa.field("ean", pa.string()),
    pa.field("raw_name", pa.string()),
    pa.field("brand", pa.string()),
    pa.field("category_path", pa.string()),
    pa.field("measurement_unit", pa.string()),
    pa.field("unit_multiplier", pa.float64()),
    pa.field("product_url", pa.string()),
    pa.field("first_seen", pa.date32()),
    pa.field("last_seen", pa.date32()),
])


def precios_path(repo: Path, dt: date) -> Path:
    """Returns the path for daily precios table: data/tablas/precios/dt=YYYY-MM-DD.parquet."""
    return Path(repo) / "data" / "tablas" / "precios" / f"dt={dt}.parquet"


def productos_path(repo: Path, period: str) -> Path:
    """Returns the path for bimonthly productos table: data/tablas/productos/<period>.parquet."""
    return Path(repo) / "data" / "tablas" / "productos" / f"{period}.parquet"


def period_of(d: date) -> str:
    """Returns the bimonthly period tag YYYY-MM_YYYY-MM for a given date."""
    start_m = ((d.month - 1) // 2) * 2 + 1
    end_m = start_m + 1
    return f"{d.year}-{start_m:02d}_{d.year}-{end_m:02d}"


def period_bounds(period: str) -> tuple[date, date]:
    """Returns (start_date, end_date) for a bimonthly period, or raises ValueError."""
    m = _PERIOD_RE.match(period)
    if not m:
        raise ValueError(f"Invalid bimonthly period format: {period}")

    y1, m1, y2, m2 = int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4))
    if y1 != y2 or m1 not in _VALID_START_MONTHS or m2 != m1 + 1:
        raise ValueError(f"Invalid bimonthly period months: {period}")

    start_date = date(y1, m1, 1)
    if m2 == 12:
        end_date = date(y1, 12, 31)
    else:
        end_date = date(y1, m2 + 1, 1) - timedelta(days=1)

    return start_date, end_date


def extract_promotions(
    retailer: str,
    raw_payload: str | None,
    sku_id: str,
    seller_id: str | None,
) -> list[str]:
    """Extracts sorted distinct promotion labels from raw JSON payload."""
    if not raw_payload:
        return []

    try:
        data = json.loads(raw_payload)
    except Exception:
        return []

    if not isinstance(data, dict):
        return []

    promos: set[str] = set()

    if retailer in VTEX_RETAILERS:
        items = data.get("items")
        if isinstance(items, list):
            target_item: dict[str, Any] | None = None
            for it in items:
                if isinstance(it, dict) and str(it.get("itemId")) == str(sku_id):
                    target_item = it
                    break

            if target_item:
                sellers = target_item.get("sellers")
                if isinstance(sellers, list) and sellers:
                    target_seller: dict[str, Any] | None = None
                    if seller_id is not None:
                        for s in sellers:
                            if isinstance(s, dict) and str(s.get("sellerId")) == str(seller_id):
                                target_seller = s
                                break
                    else:
                        for s in sellers:
                            if isinstance(s, dict) and s.get("sellerDefault") is True:
                                target_seller = s
                                break
                        if not target_seller and isinstance(sellers[0], dict):
                            target_seller = sellers[0]

                    if target_seller:
                        offer = target_seller.get("commertialOffer")
                        if isinstance(offer, dict):
                            teasers = offer.get("PromotionTeasers")
                            if isinstance(teasers, list) and teasers:
                                for t in teasers:
                                    if isinstance(t, dict):
                                        name = t.get("Name")
                                        if name and isinstance(name, str):
                                            promos.add(name.strip())
                            else:
                                raw_teasers = offer.get("Teasers")
                                if isinstance(raw_teasers, list):
                                    for t in raw_teasers:
                                        if isinstance(t, dict):
                                            name = t.get("<Name>k__BackingField")
                                            if name and isinstance(name, str):
                                                promos.add(name.strip())

    elif retailer == "tottus":
        badges = data.get("multipurposeBadges")
        if isinstance(badges, list):
            for b in badges:
                if isinstance(b, dict):
                    lbl = b.get("label")
                    if lbl and isinstance(lbl, str):
                        promos.add(lbl.strip())

    return sorted(promos)


def build_day_tables(repo: Path, dt: date) -> dict[str, int]:
    """Builds daily precios and updates bimonthly productos table from Bronze."""
    repo = Path(repo)
    bronze_dir = repo / "data" / "bronze" / f"dt={dt}"
    if not bronze_dir.exists():
        raise FileNotFoundError(f"Bronze directory not found: {bronze_dir}")

    bronze_files = sorted(str(p) for p in bronze_dir.glob("*/part-*.parquet"))
    if not bronze_files:
        raise FileNotFoundError(f"No part-*.parquet files found in {bronze_dir}")

    con = duckdb.connect()

    # 1. Build precios
    precios_target = precios_path(repo, dt)
    precios_target.parent.mkdir(parents=True, exist_ok=True)
    tmp_precios = precios_target.with_suffix(".tmp.parquet")

    precios_query = """
    WITH ranked AS (
        SELECT
            retailer,
            sku_id,
            seller_id,
            seller_name,
            category_path,
            list_price,
            selling_price,
            card_price,
            card_program,
            scraped_at,
            raw_payload,
            ROW_NUMBER() OVER (
                PARTITION BY retailer, sku_id
                ORDER BY scraped_at DESC
            ) as rn,
            FIRST_VALUE(raw_payload) OVER (
                PARTITION BY retailer, sku_id
                ORDER BY (CASE WHEN raw_payload IS NOT NULL THEN 0 ELSE 1 END), scraped_at DESC
            ) as best_payload,
            FIRST_VALUE(seller_id) OVER (
                PARTITION BY retailer, sku_id
                ORDER BY (CASE WHEN raw_payload IS NOT NULL THEN 0 ELSE 1 END), scraped_at DESC
            ) as payload_seller_id
        FROM read_parquet(?, hive_partitioning=false, union_by_name=true)
    )
    SELECT
        retailer,
        sku_id,
        seller_name,
        category_path,
        CAST(list_price AS DOUBLE) as list_price,
        CAST(selling_price AS DOUBLE) as selling_price,
        CAST(card_price AS DOUBLE) as card_price,
        card_program,
        best_payload,
        payload_seller_id
    FROM ranked
    WHERE rn = 1
    ORDER BY retailer, sku_id
    """

    cur = con.cursor()
    cur.execute(precios_query, [bronze_files])

    total_precios_rows = 0
    writer = pq.ParquetWriter(str(tmp_precios), schema=PRECIOS_SCHEMA, compression="zstd")
    try:
        while True:
            batch = cur.fetchmany(5000)
            if not batch:
                break
            total_precios_rows += len(batch)

            dt_col = [dt] * len(batch)
            ret_col = []
            sku_col = []
            sname_col = []
            cpath_col = []
            lp_col = []
            sp_col = []
            cp_col = []
            cprog_col = []
            promo_col = []

            for r in batch:
                (ret, sku, sname, cpath, lp, sp, cp, cprog, payload, sid) = r
                ret_col.append(ret)
                sku_col.append(sku)
                sname_col.append(sname)
                cpath_col.append(cpath)
                lp_col.append(lp)
                sp_col.append(sp)
                cp_col.append(cp)
                cprog_col.append(cprog)
                promo_col.append(extract_promotions(ret, payload, sku, sid))

            batch_table = pa.Table.from_arrays(
                [
                    pa.array(dt_col, type=pa.date32()),
                    pa.array(ret_col, type=pa.string()),
                    pa.array(sku_col, type=pa.string()),
                    pa.array(sname_col, type=pa.string()),
                    pa.array(cpath_col, type=pa.string()),
                    pa.array(lp_col, type=pa.float64()),
                    pa.array(sp_col, type=pa.float64()),
                    pa.array(cp_col, type=pa.float64()),
                    pa.array(cprog_col, type=pa.string()),
                    pa.array(promo_col, type=pa.list_(pa.string())),
                ],
                schema=PRECIOS_SCHEMA,
            )
            writer.write_table(batch_table)
    finally:
        writer.close()

    tmp_precios.replace(precios_target)

    # 2. Build / Update productos
    period = period_of(dt)
    prod_target = productos_path(repo, period)
    prod_target.parent.mkdir(parents=True, exist_ok=True)
    tmp_prod = prod_target.with_suffix(".tmp.parquet")

    con.execute(
        """
        CREATE TEMP TABLE day_prod AS
        SELECT
            retailer,
            sku_id,
            product_id,
            ean,
            raw_name,
            brand,
            category_path,
            measurement_unit,
            CAST(unit_multiplier AS DOUBLE) as unit_multiplier,
            product_url
        FROM (
            SELECT
                retailer,
                sku_id,
                product_id,
                ean,
                raw_name,
                brand,
                category_path,
                measurement_unit,
                unit_multiplier,
                product_url,
                ROW_NUMBER() OVER (
                    PARTITION BY retailer, sku_id
                    ORDER BY scraped_at DESC
                ) as rn
            FROM read_parquet(?, hive_partitioning=false, union_by_name=true)
        ) WHERE rn = 1
        """,
        [bronze_files],
    )

    if prod_target.exists():
        con.execute(
            f"""
            CREATE TEMP TABLE existing_prod AS
            SELECT * FROM read_parquet('{prod_target}')
            """
        )
        merge_sql = f"""
        SELECT
            COALESCE(e.retailer, d.retailer) AS retailer,
            COALESCE(e.sku_id, d.sku_id) AS sku_id,
            CASE
                WHEN d.sku_id IS NULL THEN e.product_id
                WHEN e.sku_id IS NULL THEN d.product_id
                WHEN CAST('{dt}' AS DATE) >= e.last_seen THEN d.product_id
                ELSE e.product_id
            END AS product_id,
            CASE
                WHEN d.sku_id IS NULL THEN e.ean
                WHEN e.sku_id IS NULL THEN d.ean
                WHEN CAST('{dt}' AS DATE) >= e.last_seen THEN d.ean
                ELSE e.ean
            END AS ean,
            CASE
                WHEN d.sku_id IS NULL THEN e.raw_name
                WHEN e.sku_id IS NULL THEN d.raw_name
                WHEN CAST('{dt}' AS DATE) >= e.last_seen THEN d.raw_name
                ELSE e.raw_name
            END AS raw_name,
            CASE
                WHEN d.sku_id IS NULL THEN e.brand
                WHEN e.sku_id IS NULL THEN d.brand
                WHEN CAST('{dt}' AS DATE) >= e.last_seen THEN d.brand
                ELSE e.brand
            END AS brand,
            CASE
                WHEN d.sku_id IS NULL THEN e.category_path
                WHEN e.sku_id IS NULL THEN d.category_path
                WHEN CAST('{dt}' AS DATE) >= e.last_seen THEN d.category_path
                ELSE e.category_path
            END AS category_path,
            CASE
                WHEN d.sku_id IS NULL THEN e.measurement_unit
                WHEN e.sku_id IS NULL THEN d.measurement_unit
                WHEN CAST('{dt}' AS DATE) >= e.last_seen THEN d.measurement_unit
                ELSE e.measurement_unit
            END AS measurement_unit,
            CASE
                WHEN d.sku_id IS NULL THEN e.unit_multiplier
                WHEN e.sku_id IS NULL THEN d.unit_multiplier
                WHEN CAST('{dt}' AS DATE) >= e.last_seen THEN d.unit_multiplier
                ELSE e.unit_multiplier
            END AS unit_multiplier,
            CASE
                WHEN d.sku_id IS NULL THEN e.product_url
                WHEN e.sku_id IS NULL THEN d.product_url
                WHEN CAST('{dt}' AS DATE) >= e.last_seen THEN d.product_url
                ELSE e.product_url
            END AS product_url,
            CASE
                WHEN e.sku_id IS NULL THEN CAST('{dt}' AS DATE)
                WHEN d.sku_id IS NULL THEN e.first_seen
                WHEN CAST('{dt}' AS DATE) < e.first_seen THEN CAST('{dt}' AS DATE)
                ELSE e.first_seen
            END AS first_seen,
            CASE
                WHEN e.sku_id IS NULL THEN CAST('{dt}' AS DATE)
                WHEN d.sku_id IS NULL THEN e.last_seen
                WHEN CAST('{dt}' AS DATE) > e.last_seen THEN CAST('{dt}' AS DATE)
                ELSE e.last_seen
            END AS last_seen
        FROM existing_prod e
        FULL OUTER JOIN day_prod d
            ON e.retailer = d.retailer AND e.sku_id = d.sku_id
        ORDER BY retailer, sku_id
        """
        prod_reader = con.sql(merge_sql).arrow().read_all()
    else:
        init_sql = f"""
        SELECT
            retailer,
            sku_id,
            product_id,
            ean,
            raw_name,
            brand,
            category_path,
            measurement_unit,
            unit_multiplier,
            product_url,
            CAST('{dt}' AS DATE) AS first_seen,
            CAST('{dt}' AS DATE) AS last_seen
        FROM day_prod
        ORDER BY retailer, sku_id
        """
        prod_reader = con.sql(init_sql).arrow().read_all()

    prod_table = prod_reader.cast(PRODUCTOS_SCHEMA)
    pq.write_table(prod_table, tmp_prod, compression="zstd")
    tmp_prod.replace(prod_target)
    total_productos_rows = len(prod_table)

    con.close()
    return {"precios_rows": total_precios_rows, "productos_rows": total_productos_rows}

