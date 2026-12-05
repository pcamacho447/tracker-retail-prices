from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
from datetime import date, datetime, timedelta, UTC
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

RAW_RETENTION_DAYS: int = 7
VTEX_RETAILERS: frozenset[str] = frozenset({"plazavea", "metro", "wong"})
OWN_SELLERS: dict[str, str] = {
    "plazavea": "1",
    "metro": "1",
    "wong": "1",
    "tottus": "TOTTUS_PERU",
}
TOTTUS_DEPARTMENTS: dict[str, str] = {
    "Alimentos-y-bebidas": "Alimentos y bebidas",
    "Belleza-higiene-y-salud": "Belleza, higiene y salud",
    "Utiles-de-aseo-y-limpieza": "Útiles de aseo y limpieza",
    "Mascotas": "Mascotas",
}

_PERIOD_RE = re.compile(r"^(\d{4})-(\d{2})_(\d{4})-(\d{2})$")
_TOTTUS_CAT_SLUG_RE = re.compile(r"/category/[^/]+/([^/?]+)")
_VALID_START_MONTHS = (1, 3, 5, 7, 9, 11)


def normalize_gtin(ean: str | None) -> str | None:
    """Normalizes EAN/GTIN to 14 digits with GS1 mod 10 check digit verification.

    Returns None if ean is empty, non-digit, >14 digits, <8 digits without leading zeros,
    or fails GS1 Mod-10 check digit verification.
    """
    if ean is None:
        return None
    s = ean.strip()
    if not s or not s.isdigit() or len(s) > 14:
        return None
    if len(s.lstrip("0")) < 8:
        return None
    g = s.zfill(14)
    total = sum(int(g[i]) * (3 if i % 2 == 0 else 1) for i in range(13))
    check = (10 - (total % 10)) % 10
    if check != int(g[13]):
        return None
    return g


def department_of(
    retailer: str,
    category_path: str | None,
    query_term: str | None,
) -> str | None:
    """Extracts department name for VTEX or Tottus."""
    if retailer == "tottus":
        if not query_term:
            return None
        m = _TOTTUS_CAT_SLUG_RE.search(query_term)
        if not m:
            return None
        slug = m.group(1)
        return TOTTUS_DEPARTMENTS.get(slug, slug.replace("-", " "))
    else:
        if not category_path:
            return None
        parts = [p.strip() for p in category_path.split("/") if p.strip()]
        return parts[0] if parts else None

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
    pa.field("seller_id", pa.string()),
    pa.field("es_marketplace", pa.bool_()),
    pa.field("departamento", pa.string()),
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
    pa.field("gtin", pa.string()),
    pa.field("gtin_interno", pa.bool_()),
    pa.field("last_seller_id", pa.string()),
    pa.field("es_marketplace", pa.bool_()),
    pa.field("departamento", pa.string()),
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
            availability_status,
            query_term,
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
        payload_seller_id,
        CAST(seller_id AS VARCHAR) as seller_id,
        query_term
    FROM ranked
    WHERE rn = 1
      AND (availability_status IS NULL OR availability_status != 'out_of_stock')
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
            sid_col = []
            es_mkt_col = []
            dept_col = []

            for r in batch:
                (ret, sku, sname, cpath, lp, sp, cp, cprog, payload, payload_sid, sid, qterm) = r
                if sname is None and ret == "tottus" and sid == OWN_SELLERS.get("tottus"):
                    sname = "Tottus"
                if lp is None and sp is not None:
                    lp = sp
                if sid is None:
                    es_mkt = None
                else:
                    es_mkt = bool(sid != OWN_SELLERS.get(ret))
                dept = department_of(ret, cpath, qterm)

                ret_col.append(ret)
                sku_col.append(sku)
                sname_col.append(sname)
                cpath_col.append(cpath)
                lp_col.append(lp)
                sp_col.append(sp)
                cp_col.append(cp)
                cprog_col.append(cprog)
                promo_col.append(extract_promotions(ret, payload, sku, payload_sid))
                sid_col.append(sid)
                es_mkt_col.append(es_mkt)
                dept_col.append(dept)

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
                    pa.array(sid_col, type=pa.string()),
                    pa.array(es_mkt_col, type=pa.bool_()),
                    pa.array(dept_col, type=pa.string()),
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
            product_url,
            CAST(seller_id AS VARCHAR) as last_seller_id,
            query_term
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
                seller_id,
                query_term,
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
        existing_cols = set(pq.read_schema(prod_target).names)
        e_gtin_expr = "gtin" if "gtin" in existing_cols else "CAST(NULL AS VARCHAR) AS gtin"
        e_gtin_int_expr = "gtin_interno" if "gtin_interno" in existing_cols else "CAST(NULL AS BOOLEAN) AS gtin_interno"
        e_seller_expr = "last_seller_id" if "last_seller_id" in existing_cols else "CAST(NULL AS VARCHAR) AS last_seller_id"
        e_mkt_expr = "es_marketplace" if "es_marketplace" in existing_cols else "CAST(NULL AS BOOLEAN) AS es_marketplace"
        e_dept_expr = "departamento" if "departamento" in existing_cols else "CAST(NULL AS VARCHAR) AS departamento"
        con.execute(
            f"""
            CREATE TEMP TABLE existing_prod AS
            SELECT
                retailer, sku_id, product_id, ean, raw_name, brand,
                category_path, measurement_unit, unit_multiplier, product_url,
                first_seen, last_seen,
                {e_gtin_expr},
                {e_gtin_int_expr},
                {e_seller_expr},
                {e_mkt_expr},
                {e_dept_expr}
            FROM read_parquet('{prod_target}')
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
                WHEN CAST('{dt}' AS DATE) >= e.last_seen THEN COALESCE(d.ean, e.ean)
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
            END AS last_seen,
            CASE
                WHEN d.sku_id IS NULL THEN e.last_seller_id
                WHEN e.sku_id IS NULL THEN d.last_seller_id
                WHEN CAST('{dt}' AS DATE) >= e.last_seen THEN COALESCE(d.last_seller_id, e.last_seller_id)
                ELSE e.last_seller_id
            END AS last_seller_id,
            CASE
                WHEN d.sku_id IS NULL THEN FALSE
                WHEN e.sku_id IS NULL THEN TRUE
                WHEN CAST('{dt}' AS DATE) >= e.last_seen THEN TRUE
                ELSE FALSE
            END AS _use_day_attrs,
            d.last_seller_id AS _day_seller_id,
            d.query_term AS _day_query_term,
            e.es_marketplace AS _prev_es_marketplace,
            e.departamento AS _prev_departamento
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
            CAST('{dt}' AS DATE) AS last_seen,
            last_seller_id,
            TRUE AS _use_day_attrs,
            last_seller_id AS _day_seller_id,
            query_term AS _day_query_term,
            CAST(NULL AS BOOLEAN) AS _prev_es_marketplace,
            CAST(NULL AS VARCHAR) AS _prev_departamento
        FROM day_prod
        ORDER BY retailer, sku_id
        """
        prod_reader = con.sql(init_sql).arrow().read_all()

    eans = prod_reader["ean"].to_pylist()
    gtin_list = [normalize_gtin(e) for e in eans]
    gtin_interno_list = [
        (g[1] == "2") if g is not None else None
        for g in gtin_list
    ]
    rets_list = prod_reader["retailer"].to_pylist()
    cpaths_list = prod_reader["category_path"].to_pylist()
    use_day_list = prod_reader["_use_day_attrs"].to_pylist()
    day_sid_list = prod_reader["_day_seller_id"].to_pylist()
    day_qterm_list = prod_reader["_day_query_term"].to_pylist()
    prev_mkt_list = prod_reader["_prev_es_marketplace"].to_pylist()
    prev_dept_list = prod_reader["_prev_departamento"].to_pylist()

    es_mkt_list: list[bool | None] = []
    dept_list: list[str | None] = []
    for ret, cpath, use_day, day_sid, day_qt, prev_mkt, prev_dept in zip(
        rets_list, cpaths_list, use_day_list, day_sid_list, day_qterm_list, prev_mkt_list, prev_dept_list,
        strict=True,
    ):
        if use_day:
            if day_sid is not None:
                es_mkt_list.append(bool(day_sid != OWN_SELLERS.get(ret)))
            else:
                es_mkt_list.append(prev_mkt)
            dept_list.append(department_of(ret, cpath, day_qt) or prev_dept)
        else:
            es_mkt_list.append(prev_mkt)
            dept_list.append(prev_dept)

    prod_base = prod_reader.drop_columns([
        "_use_day_attrs", "_day_seller_id", "_day_query_term", "_prev_es_marketplace", "_prev_departamento",
    ])
    # Reordenar: last_seller_id va después de gtin_interno en PRODUCTOS_SCHEMA
    last_sid_col = prod_base["last_seller_id"]
    prod_base = prod_base.drop_columns(["last_seller_id"])
    prod_table = (
        prod_base.append_column("gtin", pa.array(gtin_list, type=pa.string()))
        .append_column("gtin_interno", pa.array(gtin_interno_list, type=pa.bool_()))
        .append_column("last_seller_id", last_sid_col)
        .append_column("es_marketplace", pa.array(es_mkt_list, type=pa.bool_()))
        .append_column("departamento", pa.array(dept_list, type=pa.string()))
        .cast(PRODUCTOS_SCHEMA)
    )
    pq.write_table(prod_table, tmp_prod, compression="zstd")
    tmp_prod.replace(prod_target)
    total_productos_rows = len(prod_table)

    con.close()
    return {"precios_rows": total_precios_rows, "productos_rows": total_productos_rows}


def package_dir(repo: Path, period: str) -> Path:
    """Returns the package path: data/para_drive/retail-intel-<period>."""
    return Path(repo) / "data" / "para_drive" / f"retail-intel-{period}"


def pending_packages(repo: Path, today: date) -> list[str]:
    """Returns sorted list of closed periods with precios, without marker and without package dir."""
    repo = Path(repo)
    precios_dir = repo / "data" / "tablas" / "precios"
    if not precios_dir.exists():
        return []

    periods_with_precios: set[str] = set()
    for p in precios_dir.glob("dt=*.parquet"):
        name = p.stem
        if name.startswith("dt="):
            try:
                d = date.fromisoformat(name[3:])
                periods_with_precios.add(period_of(d))
            except ValueError:
                continue

    pending: list[str] = []
    for period in sorted(periods_with_precios):
        try:
            start_d, end_d = period_bounds(period)
        except ValueError:
            continue

        if end_d >= today:
            continue

        marker_file = repo / "data" / "tablas" / "subidos" / f"{period}.json"
        if marker_file.exists():
            continue

        pkg_dir = package_dir(repo, period)
        if pkg_dir.exists():
            continue

        pending.append(period)

    return sorted(pending)


def package_period(repo: Path, period: str) -> Path:
    """Creates bimonthly package in data/para_drive/retail-intel-<period> atomically via .tmp- dir."""
    repo = Path(repo)
    target_pkg_dir = package_dir(repo, period)
    tmp_pkg_dir = Path(repo) / "data" / "para_drive" / f".tmp-retail-intel-{period}"
    if tmp_pkg_dir.exists():
        shutil.rmtree(tmp_pkg_dir)
    tmp_pkg_dir.mkdir(parents=True, exist_ok=True)
    pkg_dir = tmp_pkg_dir

    start_d, end_d = period_bounds(period)

    precios_dir = repo / "data" / "tablas" / "precios"
    precios_files: list[tuple[date, Path]] = []
    if precios_dir.exists():
        for p in precios_dir.glob("dt=*.parquet"):
            name = p.stem
            if name.startswith("dt="):
                try:
                    d = date.fromisoformat(name[3:])
                    if start_d <= d <= end_d:
                        precios_files.append((d, p))
                except ValueError:
                    continue

    precios_files.sort(key=lambda x: x[0])
    file_paths = [str(p) for _, p in precios_files]

    precios_pkg_file = pkg_dir / f"precios_{period}.parquet"
    num_precios_rows = 0
    if file_paths:
        con = duckdb.connect()
        paths_str = ", ".join(f"'{p}'" for p in file_paths)
        available_cols = set(
            col[0]
            for col in con.sql(
                f"DESCRIBE SELECT * FROM read_parquet([{paths_str}], hive_partitioning=false, union_by_name=true)"
            ).fetchall()
        )
        select_exprs = []
        for field in PRECIOS_SCHEMA:
            fname = field.name
            if fname in available_cols:
                select_exprs.append(fname)
            else:
                select_exprs.append(f"NULL AS {fname}")
        query = (
            f"SELECT {', '.join(select_exprs)} "
            f"FROM read_parquet([{paths_str}], hive_partitioning=false, union_by_name=true) "
            f"ORDER BY dt, retailer, sku_id"
        )
        tbl = con.sql(query).arrow().read_all().cast(PRECIOS_SCHEMA)
        pq.write_table(tbl, precios_pkg_file, compression="zstd")
        num_precios_rows = len(tbl)
        con.close()
    else:
        empty_precios = pa.Table.from_arrays(
            [
                pa.array([], type=pa.date32()),
                pa.array([], type=pa.string()),
                pa.array([], type=pa.string()),
                pa.array([], type=pa.string()),
                pa.array([], type=pa.string()),
                pa.array([], type=pa.float64()),
                pa.array([], type=pa.float64()),
                pa.array([], type=pa.float64()),
                pa.array([], type=pa.string()),
                pa.array([], type=pa.list_(pa.string())),
                pa.array([], type=pa.string()),
                pa.array([], type=pa.bool_()),
                pa.array([], type=pa.string()),
            ],
            schema=PRECIOS_SCHEMA,
        )
        pq.write_table(empty_precios, precios_pkg_file, compression="zstd")

    src_prod = productos_path(repo, period)
    dst_prod = pkg_dir / f"productos_{period}.parquet"
    num_prod_rows = 0
    if src_prod.exists():
        prod_table = pq.read_table(src_prod)
        if prod_table.schema != PRODUCTOS_SCHEMA:
            eans = prod_table["ean"].to_pylist() if "ean" in prod_table.column_names else []
            if "gtin" not in prod_table.column_names:
                gtin_list = [normalize_gtin(e) for e in eans]
                prod_table = prod_table.append_column("gtin", pa.array(gtin_list, type=pa.string()))
            if "gtin_interno" not in prod_table.column_names:
                gtin_list = prod_table["gtin"].to_pylist()
                gtin_interno_list = [(g[1] == "2") if g is not None else None for g in gtin_list]
                prod_table = prod_table.append_column("gtin_interno", pa.array(gtin_interno_list, type=pa.bool_()))
            n_prod = len(prod_table)
            if "last_seller_id" not in prod_table.column_names:
                prod_table = prod_table.append_column("last_seller_id", pa.nulls(n_prod, type=pa.string()))
            if "es_marketplace" not in prod_table.column_names:
                prod_table = prod_table.append_column("es_marketplace", pa.nulls(n_prod, type=pa.bool_()))
            if "departamento" not in prod_table.column_names:
                prod_table = prod_table.append_column("departamento", pa.nulls(n_prod, type=pa.string()))
            prod_table = prod_table.cast(PRODUCTOS_SCHEMA)
            pq.write_table(prod_table, dst_prod, compression="zstd")
        else:
            shutil.copy2(src_prod, dst_prod)
        num_prod_rows = len(prod_table)
    else:
        empty_prod = pa.Table.from_arrays(
            [
                pa.array([], type=pa.string()),
                pa.array([], type=pa.string()),
                pa.array([], type=pa.string()),
                pa.array([], type=pa.string()),
                pa.array([], type=pa.string()),
                pa.array([], type=pa.string()),
                pa.array([], type=pa.string()),
                pa.array([], type=pa.string()),
                pa.array([], type=pa.float64()),
                pa.array([], type=pa.string()),
                pa.array([], type=pa.date32()),
                pa.array([], type=pa.date32()),
                pa.array([], type=pa.string()),
                pa.array([], type=pa.bool_()),
                pa.array([], type=pa.string()),
                pa.array([], type=pa.bool_()),
                pa.array([], type=pa.string()),
            ],
            schema=PRODUCTOS_SCHEMA,
        )
        pq.write_table(empty_prod, dst_prod, compression="zstd")

    reports_pkg_dir = pkg_dir / "reportes"
    reports_pkg_dir.mkdir(parents=True, exist_ok=True)
    src_rep_dir = repo / "data" / "reports"
    if src_rep_dir.exists():
        for rfile in src_rep_dir.glob("daily-*.*"):
            stem = rfile.stem
            if stem.startswith("daily-"):
                try:
                    rd = date.fromisoformat(stem[6:])
                    if start_d <= rd <= end_d:
                        shutil.copy2(rfile, reports_pkg_dir / rfile.name)
                except ValueError:
                    continue

    # Incluir respaldo pg_dump más reciente de PostgreSQL si existe (§ 7.7)
    backups_dir = repo / "data" / "backups"
    if backups_dir.exists():
        dumps = sorted(backups_dir.glob("retail_intel_*.dump"))
        if dumps:
            latest_dump = dumps[-1]
            backups_pkg_dir = pkg_dir / "backups"
            backups_pkg_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(latest_dump, backups_pkg_dir / latest_dump.name)

    dates_with_data = [d for d, _ in precios_files]
    first_day_str = str(dates_with_data[0]) if dates_with_data else "N/A"
    last_day_str = str(dates_with_data[-1]) if dates_with_data else "N/A"
    days_with_data_count = len(dates_with_data)
    if dates_with_data:
        total_calendar_span = (dates_with_data[-1] - dates_with_data[0]).days + 1
        missing_days = total_calendar_span - days_with_data_count
    else:
        missing_days = 0

    leeme_content = f"""Paquete Bimestral Retail Intel PE
===================================
Período: {period}
Primer día con datos: {first_day_str}
Último día con datos: {last_day_str}
Días con datos: {days_with_data_count}
Días faltantes entre el primero y el último: {missing_days}
Filas tabla precios: {num_precios_rows}
Filas tabla productos: {num_prod_rows}

Instrucciones de subida:
1. Sube esta carpeta completa a tu Drive y luego corre `make subido PERIODO={period}`.
2. Para consultar el historial en el futuro, bájala a `data/historial/` y corre `make historial`.
"""
    (pkg_dir / "LEEME.txt").write_text(leeme_content, encoding="utf-8")

    sha_lines: list[str] = []
    for item in sorted(pkg_dir.rglob("*")):
        if item.is_file() and item.name != "SHA256SUMS":
            rel_path = item.relative_to(pkg_dir).as_posix()
            h = hashlib.sha256(item.read_bytes()).hexdigest()
            sha_lines.append(f"{h}  {rel_path}\n")

    sha_lines.sort()
    (pkg_dir / "SHA256SUMS").write_text("".join(sha_lines), encoding="utf-8")

    target_pkg_dir.parent.mkdir(parents=True, exist_ok=True)
    if target_pkg_dir.exists():
        shutil.rmtree(target_pkg_dir)
    os.replace(tmp_pkg_dir, target_pkg_dir)

    return target_pkg_dir


def mark_uploaded(repo: Path, period: str, today: date) -> list[Path]:
    """Validates package checksums, records upload marker, and removes local period files."""
    repo = Path(repo)
    start_d, end_d = period_bounds(period)
    if end_d >= today:
        raise ValueError(f"Period {period} is not closed yet (ends on {end_d}, today is {today})")

    pkg_dir = package_dir(repo, period)
    if not pkg_dir.exists():
        raise FileNotFoundError(f"Package directory not found: {pkg_dir}")

    sums_file = pkg_dir / "SHA256SUMS"
    if not sums_file.exists():
        raise RuntimeError(f"SHA256SUMS missing in {pkg_dir}")

    lines = sums_file.read_text(encoding="utf-8").strip().splitlines()
    if not lines:
        raise RuntimeError(f"SHA256SUMS is empty in {pkg_dir}")

    files_dict: dict[str, str] = {}
    for line in lines:
        parts = line.split("  ", 1)
        if len(parts) != 2:
            raise RuntimeError(f"Invalid line format in SHA256SUMS: {line}")
        expected_hash, rel_path = parts
        target_file = pkg_dir / rel_path
        if not target_file.exists():
            raise RuntimeError(f"File missing from package: {rel_path}")
        actual_hash = hashlib.sha256(target_file.read_bytes()).hexdigest()
        if actual_hash != expected_hash:
            raise RuntimeError(f"Checksum mismatch for {rel_path}: expected {expected_hash}, got {actual_hash}")
        files_dict[rel_path] = expected_hash

    # Record days of period precios before deleting
    packaged_days: list[str] = []
    precios_dir = repo / "data" / "tablas" / "precios"
    if precios_dir.exists():
        for p in sorted(precios_dir.glob("dt=*.parquet")):
            name = p.stem
            if name.startswith("dt="):
                try:
                    d = date.fromisoformat(name[3:])
                    if start_d <= d <= end_d:
                        packaged_days.append(d.isoformat())
                except ValueError:
                    pass
    packaged_days.sort()

    # Write marker FIRST
    marker_dir = repo / "data" / "tablas" / "subidos"
    marker_dir.mkdir(parents=True, exist_ok=True)
    marker_file = marker_dir / f"{period}.json"
    marker_data = {
        "period": period,
        "marked_at": datetime.now(UTC).isoformat(),
        "days": packaged_days,
        "files": files_dict,
    }
    marker_file.write_text(json.dumps(marker_data, indent=2), encoding="utf-8")

    deleted: list[Path] = []

    # Delete package folder
    if pkg_dir.exists():
        shutil.rmtree(pkg_dir)
        deleted.append(pkg_dir)

    # Delete daily precios for this period
    precios_dir = repo / "data" / "tablas" / "precios"
    if precios_dir.exists():
        for p in list(precios_dir.glob("dt=*.parquet")):
            name = p.stem
            if name.startswith("dt="):
                try:
                    d = date.fromisoformat(name[3:])
                    if start_d <= d <= end_d:
                        p.unlink()
                        deleted.append(p)
                except ValueError:
                    pass

    # Delete bimonthly productos table
    prod_file = productos_path(repo, period)
    if prod_file.exists():
        prod_file.unlink()
        deleted.append(prod_file)

    return deleted


def prune_raw(repo: Path, today: date, retention_days: int = RAW_RETENTION_DAYS) -> list[date]:
    """Prunes raw bronze, catalog and logs for days older than retention_days with existing tables or marker."""
    repo = Path(repo)
    bronze_dir = repo / "data" / "bronze"
    if not bronze_dir.exists():
        return []

    cutoff = today - timedelta(days=retention_days)
    pruned: list[date] = []

    for d_dir in sorted(bronze_dir.glob("dt=*")):
        if not d_dir.is_dir():
            continue
        try:
            d = date.fromisoformat(d_dir.name[3:])
        except ValueError:
            continue

        if d < cutoff:
            period = period_of(d)
            marker_file = repo / "data" / "tablas" / "subidos" / f"{period}.json"
            has_precios = precios_path(repo, d).exists()
            marker_authorizes = False
            if marker_file.exists():
                try:
                    m_data = json.loads(marker_file.read_text(encoding="utf-8"))
                    days_list = m_data.get("days")
                    if isinstance(days_list, list) and d.isoformat() in days_list:
                        marker_authorizes = True
                except Exception:
                    marker_authorizes = False

            if has_precios or marker_authorizes:
                shutil.rmtree(d_dir)
                cat_dir = repo / "data" / "catalog" / f"dt={d}"
                if cat_dir.exists():
                    shutil.rmtree(cat_dir)
                logs_dir = repo / "data" / "logs" / f"dt={d}"
                if logs_dir.exists():
                    shutil.rmtree(logs_dir)
                pruned.append(d)

    return sorted(pruned)


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Gestión de tablas livianas y paquetes bimestrales")
    subparsers = parser.add_subparsers(dest="subcommand", required=True)

    build_p = subparsers.add_parser("build", help="Construir tablas de un día")
    build_p.add_argument("--dt", required=True, help="Fecha en formato YYYY-MM-DD")
    build_p.add_argument("--repo", default=".", help="Ruta al repositorio")

    subido_p = subparsers.add_parser("subido", help="Marcar paquete bimestral como subido a Drive")
    subido_p.add_argument("periodo", help="Período bimestral YYYY-MM_YYYY-MM")
    subido_p.add_argument("--repo", default=".", help="Ruta al repositorio")

    try:
        args = parser.parse_args(argv)
        repo = Path(args.repo).resolve()
        if args.subcommand == "build":
            target_dt = date.fromisoformat(args.dt)
            res = build_day_tables(repo, target_dt)
            print(f"Tablas construidas para {target_dt}: precios={res['precios_rows']} filas, productos={res['productos_rows']} filas")
            return 0
        elif args.subcommand == "subido":
            today = date.today()
            deleted = mark_uploaded(repo, args.periodo, today)
            print(f"Paquete {args.periodo} marcado como subido. Elementos eliminados: {len(deleted)}")
            return 0
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())


