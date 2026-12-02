from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
import json
import math
from pathlib import Path
import re
import statistics
from typing import Any

import duckdb

VTEX_RETAILERS: frozenset[str] = frozenset({"plazavea", "metro", "wong"})


@dataclass(frozen=True)
class ParsedPayloadPrices:
    """Prices and unit metadata independently re-parsed from a Bronze raw_payload."""

    list_price: float | None
    selling_price: float | None
    unit_multiplier: float | None
    measurement_unit: str | None
    seller_found: bool
    parse_error: str | None


def _positive_float(val: Any) -> float | None:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return None
    num = float(val)
    return num if math.isfinite(num) and num > 0.0 else None


def _finite_float(val: Any) -> float | None:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return None
    num = float(val)
    return num if math.isfinite(num) else None


def _is_thousands_grouped(s: str, sep: str) -> bool:
    parts = s.split(sep)
    if len(parts) < 2:
        return False
    head = parts[0]
    if not head or len(head) > 3 or head.startswith("0") or not head.isdigit():
        return False
    return all(len(part) == 3 and part.isdigit() for part in parts[1:])


def _parse_falabella_price(raw: Any) -> float | None:
    scalar = raw[0] if isinstance(raw, list) and raw else raw
    if isinstance(scalar, list):
        return None

    direct = _positive_float(scalar)
    if direct is not None:
        return direct

    if not isinstance(scalar, str):
        return None

    segment = scalar.split("-", 1)[0]
    first_digit = next((idx for idx, ch in enumerate(segment) if ch.isdigit()), None)
    if first_digit is None:
        return None

    filtered = "".join(
        ch for ch in segment[first_digit:] if ch.isdigit() or ch in {".", ","}
    )
    if not filtered:
        return None

    if "." in filtered and "," in filtered:
        if filtered.rfind(".") > filtered.rfind(","):
            normalized = filtered.replace(",", "")
        else:
            normalized = filtered.replace(".", "").replace(",", ".")
    elif "," in filtered:
        if _is_thousands_grouped(filtered, ","):
            normalized = filtered.replace(",", "")
        else:
            normalized = filtered.replace(",", ".")
    else:
        normalized = filtered

    try:
        parsed = float(normalized)
    except ValueError:
        return None
    return parsed if math.isfinite(parsed) and parsed > 0.0 else None


def _select_vtex_seller(
    sellers: list[Any], seller_id: str | None
) -> tuple[dict[str, Any] | None, bool]:
    if seller_id is not None:
        target = str(seller_id)
        for seller in sellers:
            if isinstance(seller, dict) and str(seller.get("sellerId")) == target:
                return seller, True

    fallback: dict[str, Any] | None = None
    for seller in sellers:
        if isinstance(seller, dict) and seller.get("sellerDefault") is True:
            fallback = seller
            break
    if fallback is None:
        for seller in sellers:
            if isinstance(seller, dict):
                fallback = seller
                break

    if fallback is None:
        return None, False
    return fallback, seller_id is None


def _parse_vtex_payload(
    sku_id: str, seller_id: str | None, data: dict[str, Any]
) -> ParsedPayloadPrices:
    items = data.get("items")
    if not isinstance(items, list):
        return ParsedPayloadPrices(None, None, None, None, False, "missing_items")

    target_sku = str(sku_id)
    target_item: dict[str, Any] | None = None
    for item in items:
        if isinstance(item, dict) and str(item.get("itemId")) == target_sku:
            target_item = item
            break

    if target_item is None:
        return ParsedPayloadPrices(None, None, None, None, False, "sku_not_found")

    raw_mu = target_item.get("measurementUnit")
    measurement_unit = (
        raw_mu.strip() if isinstance(raw_mu, str) and raw_mu.strip() else None
    )
    unit_multiplier = _finite_float(target_item.get("unitMultiplier"))

    sellers = target_item.get("sellers")
    if not isinstance(sellers, list) or not sellers:
        return ParsedPayloadPrices(
            None, None, unit_multiplier, measurement_unit, False, None
        )

    target_seller, seller_found = _select_vtex_seller(sellers, seller_id)
    if target_seller is None:
        return ParsedPayloadPrices(
            None, None, unit_multiplier, measurement_unit, False, None
        )

    offer = target_seller.get("commertialOffer")
    if not isinstance(offer, dict):
        return ParsedPayloadPrices(
            None, None, unit_multiplier, measurement_unit, seller_found, "missing_offer"
        )

    list_price = _positive_float(offer.get("ListPrice"))
    selling_price = _positive_float(offer.get("Price"))
    return ParsedPayloadPrices(
        list_price=list_price,
        selling_price=selling_price,
        unit_multiplier=unit_multiplier,
        measurement_unit=measurement_unit,
        seller_found=seller_found,
        parse_error=None,
    )


def _parse_falabella_payload(data: dict[str, Any]) -> ParsedPayloadPrices:
    prices = data.get("prices")
    if not isinstance(prices, list):
        return ParsedPayloadPrices(None, None, None, None, False, "missing_prices")

    normal_price: float | None = None
    internet_price: float | None = None
    event_price: float | None = None

    for entry in prices:
        if not isinstance(entry, dict):
            continue
        kind = entry.get("type")
        val = _parse_falabella_price(entry.get("price"))
        if val is None:
            continue
        if kind == "normalPrice":
            normal_price = val
        elif kind == "internetPrice":
            internet_price = val
        elif kind == "eventPrice":
            event_price = val

    candidates = [p for p in (event_price, internet_price) if p is not None]
    selling_price = min(candidates) if candidates else normal_price
    return ParsedPayloadPrices(
        list_price=normal_price,
        selling_price=selling_price,
        unit_multiplier=None,
        measurement_unit=None,
        seller_found=True,
        parse_error=None,
    )


def parse_bronze_payload_prices(
    retailer: str,
    sku_id: str,
    seller_id: str | None,
    raw_payload: str | None,
) -> ParsedPayloadPrices:
    """Re-parses Bronze JSON raw_payload independently from Rust ingestor outputs."""
    if raw_payload is None:
        return ParsedPayloadPrices(None, None, None, None, False, "missing_payload")
    if not raw_payload.strip():
        return ParsedPayloadPrices(None, None, None, None, False, "empty_payload")

    try:
        data = json.loads(raw_payload)
    except json.JSONDecodeError as exc:
        return ParsedPayloadPrices(None, None, None, None, False, f"json_error:{exc.msg}")

    if not isinstance(data, dict):
        return ParsedPayloadPrices(None, None, None, None, False, "non_object_payload")

    if retailer in VTEX_RETAILERS:
        return _parse_vtex_payload(sku_id, seller_id, data)
    if retailer == "tottus":
        return _parse_falabella_payload(data)
    return ParsedPayloadPrices(
        None, None, None, None, False, f"unsupported_retailer:{retailer}"
    )


def _prices_differ(a: float | None, b: float | None, tol: float) -> bool:
    if a is None and b is None:
        return False
    if a is None or b is None:
        return True
    return abs(a - b) > tol


def _new_retailer_bucket() -> dict[str, int]:
    return {
        "audited": 0,
        "in_precios": 0,
        "matched": 0,
        "payload_vs_bronze_mismatches": 0,
        "bronze_vs_precios_mismatches": 0,
        "list_price_fill_ignored": 0,
        "parse_errors": 0,
        "inversions_selling_gt_list": 0,
        "inversions_card_gt_selling": 0,
        "selling_non_positive": 0,
        "inversions_total": 0,
        "missing_in_precios": 0,
        "missing_in_bronze": 0,
    }


def _resolve_bronze_parquet_files(bronze_dt_dir: Path) -> list[str]:
    bronze_dir = Path(bronze_dt_dir)
    if not bronze_dir.exists():
        raise FileNotFoundError(f"Bronze directory not found: {bronze_dir}")
    files = sorted(str(p) for p in bronze_dir.glob("*/part-*.parquet"))
    if not files:
        files = sorted(str(p) for p in bronze_dir.glob("*.parquet"))
    if not files:
        raise FileNotFoundError(f"No parquet files found in {bronze_dir}")
    return files


def _audit_payload_vs_bronze(
    retailer: str,
    sku_id: str,
    b_list_price: float | None,
    b_selling_price: float | None,
    b_measurement_unit: str | None,
    b_unit_multiplier: float | None,
    b_raw_payload: str | None,
    b_payload_seller_id: str | None,
    p_list_price: float | None,
    p_selling_price: float | None,
    tol: float,
    record_metric: Any,
    add_discrepancia: Any,
) -> ParsedPayloadPrices:
    parsed = parse_bronze_payload_prices(
        retailer=retailer,
        sku_id=sku_id,
        seller_id=b_payload_seller_id,
        raw_payload=b_raw_payload,
    )
    if parsed.parse_error is not None:
        record_metric("parse_errors")
        add_discrepancia(
            retailer, sku_id, "parse_error", "raw_payload", parsed.parse_error, None, None
        )
        return parsed

    if _prices_differ(parsed.list_price, b_list_price, tol):
        record_metric("payload_vs_bronze_mismatches")
        add_discrepancia(
            retailer,
            sku_id,
            "payload_vs_bronze",
            "list_price",
            parsed.list_price,
            b_list_price,
            p_list_price,
        )
    if _prices_differ(parsed.selling_price, b_selling_price, tol):
        record_metric("payload_vs_bronze_mismatches")
        add_discrepancia(
            retailer,
            sku_id,
            "payload_vs_bronze",
            "selling_price",
            parsed.selling_price,
            b_selling_price,
            p_selling_price,
        )
    if retailer in VTEX_RETAILERS:
        if _prices_differ(parsed.unit_multiplier, b_unit_multiplier, 1e-6):
            record_metric("payload_vs_bronze_mismatches")
            add_discrepancia(
                retailer,
                sku_id,
                "payload_vs_bronze",
                "unit_multiplier",
                parsed.unit_multiplier,
                b_unit_multiplier,
                None,
            )
        norm_b_mu = (
            b_measurement_unit.strip()
            if isinstance(b_measurement_unit, str) and b_measurement_unit.strip()
            else None
        )
        if parsed.measurement_unit != norm_b_mu:
            record_metric("payload_vs_bronze_mismatches")
            add_discrepancia(
                retailer,
                sku_id,
                "payload_vs_bronze",
                "measurement_unit",
                parsed.measurement_unit,
                norm_b_mu,
                None,
            )
    return parsed


def _audit_bronze_vs_precios_fields(
    retailer: str,
    sku_id: str,
    parsed: ParsedPayloadPrices | None,
    b_seller_id: str | None,
    b_payload_seller_id: str | None,
    b_list_price: float | None,
    b_selling_price: float | None,
    b_card_price: float | None,
    p_seller_id: str | None,
    p_list_price: float | None,
    p_selling_price: float | None,
    p_card_price: float | None,
    tol: float,
    record_metric: Any,
    add_discrepancia: Any,
) -> None:
    # Expected fill in scripts/tables.py:322: list_price = selling_price when bronze.list_price is None.
    expected_list_fill = (
        b_list_price is None
        and p_list_price is not None
        and p_selling_price is not None
        and abs(p_list_price - p_selling_price) <= tol
    )
    if expected_list_fill:
        record_metric("list_price_fill_ignored")
    elif _prices_differ(b_list_price, p_list_price, tol):
        record_metric("bronze_vs_precios_mismatches")
        add_discrepancia(
            retailer,
            sku_id,
            "bronze_vs_precios",
            "list_price",
            parsed.list_price if parsed else None,
            b_list_price,
            p_list_price,
        )

    if _prices_differ(b_selling_price, p_selling_price, tol):
        record_metric("bronze_vs_precios_mismatches")
        add_discrepancia(
            retailer,
            sku_id,
            "bronze_vs_precios",
            "selling_price",
            parsed.selling_price if parsed else None,
            b_selling_price,
            p_selling_price,
        )

    if _prices_differ(b_card_price, p_card_price, tol):
        record_metric("bronze_vs_precios_mismatches")
        add_discrepancia(
            retailer,
            sku_id,
            "bronze_vs_precios",
            "card_price",
            None,
            b_card_price,
            p_card_price,
        )

    norm_b_sid = b_seller_id if b_seller_id not in ("", None) else None
    norm_p_sid = p_seller_id if p_seller_id not in ("", None) else None
    if norm_b_sid != norm_p_sid:
        record_metric("bronze_vs_precios_mismatches")
        add_discrepancia(
            retailer,
            sku_id,
            "bronze_vs_precios",
            "seller_id",
            b_payload_seller_id,
            norm_b_sid,
            norm_p_sid,
        )


def _audit_inversions(
    retailer: str,
    sku_id: str,
    parsed: ParsedPayloadPrices | None,
    in_precios: bool,
    b_list_price: float | None,
    b_selling_price: float | None,
    b_card_price: float | None,
    p_list_price: float | None,
    p_selling_price: float | None,
    p_card_price: float | None,
    tol: float,
    record_metric: Any,
    add_discrepancia: Any,
) -> None:
    chk_list = p_list_price if in_precios else b_list_price
    chk_selling = p_selling_price if in_precios else b_selling_price
    chk_card = p_card_price if in_precios else b_card_price

    if chk_selling is not None and chk_selling <= 0.0:
        record_metric("selling_non_positive")
        record_metric("inversions_total")
        add_discrepancia(
            retailer,
            sku_id,
            "inversion",
            "selling_non_positive",
            parsed.selling_price if parsed else None,
            b_selling_price,
            p_selling_price,
        )

    if chk_selling is not None and chk_list is not None and chk_selling > chk_list + tol:
        record_metric("inversions_selling_gt_list")
        record_metric("inversions_total")
        add_discrepancia(
            retailer,
            sku_id,
            "inversion",
            "inversion_selling_gt_list",
            (
                f"list={parsed.list_price},selling={parsed.selling_price}"
                if parsed
                else None
            ),
            f"list={b_list_price},selling={b_selling_price}",
            f"list={p_list_price},selling={p_selling_price}",
        )

    if chk_card is not None and chk_selling is not None and chk_card > chk_selling + tol:
        record_metric("inversions_card_gt_selling")
        record_metric("inversions_total")
        add_discrepancia(
            retailer,
            sku_id,
            "inversion",
            "inversion_card_gt_selling",
            None,
            f"selling={b_selling_price},card={b_card_price}",
            f"selling={p_selling_price},card={p_card_price}",
        )


def audit_bronze_vs_precios(
    con: duckdb.DuckDBPyConnection,
    bronze_dt_dir: Path,
    target_dt: str = "2026-12-01",
    tol: float = 0.01,
) -> dict[str, Any]:
    """Audits Bronze raw_payload -> Bronze columns -> precios table fidelity in streaming."""
    bronze_files = _resolve_bronze_parquet_files(bronze_dt_dir)

    query = """
    WITH ranked AS (
        SELECT
            retailer,
            sku_id,
            CAST(seller_id AS VARCHAR) AS seller_id,
            CAST(list_price AS DOUBLE) AS list_price,
            CAST(selling_price AS DOUBLE) AS selling_price,
            CAST(card_price AS DOUBLE) AS card_price,
            measurement_unit,
            CAST(unit_multiplier AS DOUBLE) AS unit_multiplier,
            raw_payload,
            availability_status,
            scraped_at,
            ROW_NUMBER() OVER (
                PARTITION BY retailer, sku_id
                ORDER BY scraped_at DESC
            ) AS rn,
            FIRST_VALUE(raw_payload) OVER (
                PARTITION BY retailer, sku_id
                ORDER BY (CASE WHEN raw_payload IS NOT NULL THEN 0 ELSE 1 END), scraped_at DESC
            ) AS best_payload,
            FIRST_VALUE(CAST(seller_id AS VARCHAR)) OVER (
                PARTITION BY retailer, sku_id
                ORDER BY (CASE WHEN raw_payload IS NOT NULL THEN 0 ELSE 1 END), scraped_at DESC
            ) AS payload_seller_id
        FROM read_parquet(?, hive_partitioning=false, union_by_name=true)
    ),
    bronze_dedup AS (
        SELECT
            retailer,
            sku_id,
            seller_id,
            list_price,
            selling_price,
            card_price,
            measurement_unit,
            unit_multiplier,
            best_payload,
            payload_seller_id
        FROM ranked
        WHERE rn = 1
          AND (availability_status IS NULL OR availability_status != 'out_of_stock')
    ),
    precios_day AS (
        SELECT
            retailer,
            sku_id,
            CAST(list_price AS DOUBLE) AS list_price,
            CAST(selling_price AS DOUBLE) AS selling_price,
            CAST(card_price AS DOUBLE) AS card_price,
            CAST(seller_id AS VARCHAR) AS seller_id
        FROM precios
        WHERE dt = CAST(? AS DATE)
    )
    SELECT
        COALESCE(b.retailer, p.retailer) AS retailer,
        COALESCE(b.sku_id, p.sku_id) AS sku_id,
        (b.sku_id IS NOT NULL) AS in_bronze,
        (p.sku_id IS NOT NULL) AS in_precios,
        b.seller_id AS b_seller_id,
        b.list_price AS b_list_price,
        b.selling_price AS b_selling_price,
        b.card_price AS b_card_price,
        b.measurement_unit AS b_measurement_unit,
        b.unit_multiplier AS b_unit_multiplier,
        b.best_payload AS b_raw_payload,
        b.payload_seller_id AS b_payload_seller_id,
        p.list_price AS p_list_price,
        p.selling_price AS p_selling_price,
        p.card_price AS p_card_price,
        p.seller_id AS p_seller_id
    FROM bronze_dedup b
    FULL OUTER JOIN precios_day p
      ON b.retailer = p.retailer AND b.sku_id = p.sku_id
    ORDER BY 1, 2
    """

    totals = _new_retailer_bucket()
    by_retailer: dict[str, dict[str, int]] = {}
    discrepancias: list[dict[str, Any]] = []

    def add_discrepancia(
        retailer: str,
        sku_id: str,
        capa: str,
        campo: str,
        valor_payload: Any,
        valor_bronze: Any,
        valor_precios: Any,
    ) -> None:
        discrepancias.append(
            {
                "retailer": retailer,
                "sku_id": sku_id,
                "capa": capa,
                "campo": campo,
                "valor_payload": valor_payload,
                "valor_bronze": valor_bronze,
                "valor_precios": valor_precios,
            }
        )

    cur = con.cursor()
    cur.execute(query, [bronze_files, target_dt])

    while True:
        batch = cur.fetchmany(2000)
        if not batch:
            break

        for row in batch:
            (
                retailer,
                sku_id,
                in_bronze,
                in_precios,
                b_seller_id,
                b_list_price,
                b_selling_price,
                b_card_price,
                b_measurement_unit,
                b_unit_multiplier,
                b_raw_payload,
                b_payload_seller_id,
                p_list_price,
                p_selling_price,
                p_card_price,
                p_seller_id,
            ) = row

            ret_bucket = by_retailer.setdefault(retailer, _new_retailer_bucket())

            def record_metric(key: str, _rb: dict[str, int] = ret_bucket) -> None:
                totals[key] += 1
                _rb[key] += 1

            parsed: ParsedPayloadPrices | None = None
            if in_bronze:
                record_metric("audited")
                parsed = _audit_payload_vs_bronze(
                    retailer=retailer,
                    sku_id=sku_id,
                    b_list_price=b_list_price,
                    b_selling_price=b_selling_price,
                    b_measurement_unit=b_measurement_unit,
                    b_unit_multiplier=b_unit_multiplier,
                    b_raw_payload=b_raw_payload,
                    b_payload_seller_id=b_payload_seller_id,
                    p_list_price=p_list_price,
                    p_selling_price=p_selling_price,
                    tol=tol,
                    record_metric=record_metric,
                    add_discrepancia=add_discrepancia,
                )

            if in_precios:
                record_metric("in_precios")

            if in_bronze and not in_precios:
                record_metric("missing_in_precios")
                add_discrepancia(
                    retailer,
                    sku_id,
                    "presencia",
                    "missing_in_precios",
                    parsed.selling_price if parsed else None,
                    b_selling_price,
                    None,
                )
            elif in_precios and not in_bronze:
                record_metric("missing_in_bronze")
                add_discrepancia(
                    retailer,
                    sku_id,
                    "presencia",
                    "missing_in_bronze",
                    None,
                    None,
                    p_selling_price,
                )
            elif in_bronze and in_precios:
                record_metric("matched")
                _audit_bronze_vs_precios_fields(
                    retailer=retailer,
                    sku_id=sku_id,
                    parsed=parsed,
                    b_seller_id=b_seller_id,
                    b_payload_seller_id=b_payload_seller_id,
                    b_list_price=b_list_price,
                    b_selling_price=b_selling_price,
                    b_card_price=b_card_price,
                    p_seller_id=p_seller_id,
                    p_list_price=p_list_price,
                    p_selling_price=p_selling_price,
                    p_card_price=p_card_price,
                    tol=tol,
                    record_metric=record_metric,
                    add_discrepancia=add_discrepancia,
                )

            _audit_inversions(
                retailer=retailer,
                sku_id=sku_id,
                parsed=parsed,
                in_precios=bool(in_precios),
                b_list_price=b_list_price,
                b_selling_price=b_selling_price,
                b_card_price=b_card_price,
                p_list_price=p_list_price,
                p_selling_price=p_selling_price,
                p_card_price=p_card_price,
                tol=tol,
                record_metric=record_metric,
                add_discrepancia=add_discrepancia,
            )

    return {
        "target_dt": target_dt,
        "tol": tol,
        "total_audited": totals["audited"],
        "total_in_precios": totals["in_precios"],
        "total_matched": totals["matched"],
        "payload_vs_bronze_mismatches": totals["payload_vs_bronze_mismatches"],
        "bronze_vs_precios_mismatches": totals["bronze_vs_precios_mismatches"],
        "list_price_fill_ignored": totals["list_price_fill_ignored"],
        "parse_errors": totals["parse_errors"],
        "inversions_selling_gt_list": totals["inversions_selling_gt_list"],
        "inversions_card_gt_selling": totals["inversions_card_gt_selling"],
        "selling_non_positive": totals["selling_non_positive"],
        "inversions_total": totals["inversions_total"],
        "missing_in_precios": totals["missing_in_precios"],
        "missing_in_bronze": totals["missing_in_bronze"],
        "by_retailer": by_retailer,
        "discrepancias": discrepancias,
    }


def modified_z_scores_log(values: list[float]) -> list[float | None]:
    """Computes robust modified z-scores on log10(values), returning None if MAD == 0."""
    if not values:
        return []

    logs: list[float | None] = []
    valid_logs: list[float] = []
    for val in values:
        num = _positive_float(val)
        if num is None:
            logs.append(None)
        else:
            lv = math.log10(num)
            logs.append(lv)
            valid_logs.append(lv)

    if not valid_logs:
        return [None] * len(values)

    med = statistics.median(valid_logs)
    mad = statistics.median(abs(x - med) for x in valid_logs)
    if mad == 0.0:
        return [None] * len(values)

    scale = 0.6745 / mad
    return [scale * (lv - med) if lv is not None else None for lv in logs]


def _linear_quantile(sorted_vals: list[float], q: float) -> float:
    pos = q * (len(sorted_vals) - 1)
    lo = math.floor(pos)
    hi = math.ceil(pos)
    if lo == hi:
        return sorted_vals[lo]
    return sorted_vals[lo] + (pos - lo) * (sorted_vals[hi] - sorted_vals[lo])


def iqr_upper_fence(values: list[float], k: float = 3.0) -> float | None:
    """Computes Q3 + k * (Q3 - Q1) using linear interpolation when n >= 4."""
    clean = sorted(num for val in values if (num := _finite_float(val)) is not None)
    if len(clean) < 4:
        return None

    q1 = _linear_quantile(clean, 0.25)
    q3 = _linear_quantile(clean, 0.75)
    return q3 + k * (q3 - q1)


def wilson_ci(
    successes: int,
    total: int,
    z: float = 1.959963984540054,
) -> tuple[float, float]:
    """Computes exact Wilson score confidence interval bounds for a proportion."""
    if total <= 0:
        return (0.0, 0.0)
    if successes < 0 or successes > total:
        raise ValueError(f"successes ({successes}) must be in [0, {total}]")

    p = successes / total
    z2 = z * z
    denom = 1.0 + z2 / total
    center = (p + z2 / (2.0 * total)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * total)) / total)) / denom
    return (max(0.0, center - half), min(1.0, center + half))


_MG_DOSE_RE = re.compile(r"\b\d+(?:[.,]\d+)?\s*mg\b", re.IGNORECASE)
_MG_SUPPLEMENT_RE = re.compile(
    r"(?:\b|\d)(?:suplemento|tableta?s?|c[aá]ps(?:ula)?s?|tabs?|vitamina?s?|"
    r"zinc|magnesio|omega|nicotina|calcio|hierro|col[aá]geno|melatonina|"
    r"probi[oó]ticos?|biotina|comprimidos?|softgels?|pastillas?)\b",
    re.IGNORECASE,
)
_MULTIPACK_RE = re.compile(
    r"\b(\d{2,3})\s*(?:sobres?|bolsitas?|sachets?|unidades?|un|unid\.?|und\.?|"
    r"tabs?|caps(?:ulas?)?|c[aá]ps(?:ulas?)?)\b",
    re.IGNORECASE,
)
_TYPO_1G_RE = re.compile(r"\b1\s*gr?\b", re.IGNORECASE)
_TYPO_1G_FOOD_RE = re.compile(
    r"\b(?:harina|arroz|az[uú]car|avena|sal|quinua|fideos?|lentejas?|frejol(?:es)?|aceite)\b",
    re.IGNORECASE,
)
_TYPO_3785ML_RE = re.compile(r"\b3[.,]785\s*ml\b", re.IGNORECASE)
_TYPO_175ML_RE = re.compile(r"\b1[.,]75\s*ml\b", re.IGNORECASE)
_TYPO_1ML_RE = re.compile(r"\b1\s*ml\b", re.IGNORECASE)
_TYPO_1ML_LIQUID_RE = re.compile(
    r"\b(?:pisco|vino|ron|whisky|whiskey|gin|vodka|cerveza|licor|gaseosa|agua|"
    r"jugo|n[eé]ctar|refresco|detergente|lej[ií]a|suavizante|quitamanchas|"
    r"lavavajillas?|limpiador|desinfectante|shampoo|acondicionador)\b",
    re.IGNORECASE,
)
_SMALL_SPICE_RE = re.compile(
    r"\b(?:azafr[aá]n|especia|vainilla|cardamomo|trufa|canela|clavo|pimienta|"
    r"comino|or[eé]gano|romero|tomillo|c[uú]rcuma)\b",
    re.IGNORECASE,
)
_SMALL_COSMETIC_RE = re.compile(
    r"\b(?:s[eé]rum|serum|contorno|ampolla|gotas|aceite\s+esencial|pipeta|"
    r"fotoprotector|protector\s+solar|bloqueador|u[nñ]as|esmalte|labial|"
    r"r[ií]mel|m[aá]scara|corrector|delineador|crema\s+facial|gel\s+facial)\b",
    re.IGNORECASE,
)

_FMCG_COTIDIANO_RE = re.compile(
    r"\b(?:shampoo|acondicionador|jab[oó]n(?:es)?|arroz|leche|galletas?|"
    r"detergentes?|suavizantes?|lej[ií]a|papel\s+higi[eé]nico|pa[nñ]ales?|"
    r"pasta\s+dental|crema\s+dental|cepillo\s+dental|desodorantes?|at[uú]n|"
    r"aceites?|az[uú]car|fideos?|pan(?:es)?|caf[eé]|t[eé]|gaseosas?|aguas?|"
    r"jugos?|cereales?|yogurt?s?|quesos?|mantequillas?|salchichas?|pollos?|"
    r"harinas?|avenas?|sal|salsas?|ketchup|mayonesa|mostaza|mermelada|"
    r"chocolates?|caramelos?|chicles?|snacks?|toallas?\s+higi[eé]nicas?|"
    r"lavavajillas?|limpiadores?|desinfectantes?)\b",
    re.IGNORECASE,
)
_GROCERY_HYGIENE_TAXO_RE = re.compile(
    r"(?:higiene|belleza|cuidado\s+personal|cremas|abarrotes|alimentos|"
    r"bebidas|l[aá]cteos|limpieza|despensa|carnes|frutas|verduras)",
    re.IGNORECASE,
)
_BIG_NON_GROCERY_ITEM_RE = re.compile(
    r"\b(?:colch[oó]n|cama|box\s+tarima|tarima|mueble|sof[aá]|sill[oó]n|"
    r"escritorio|ropero|comedor|horno|cocina|refrigeradora|frigobar|lavadora|"
    r"secadora|televisor|smart\s*tv|laptop|notebook|celular|smartphone|"
    r"bicicleta|aire\s+acondicionado|electro)\b",
    re.IGNORECASE,
)
_LUXURY_OR_ELECTRO_ITEM_RE = re.compile(
    r"\b(?:vino|whisky|whiskey|cognac|co[nñ]ac|champagne|espumante|pisco|ron|"
    r"gin|vodka|tequila|licor|jam[oó]n\s+ib[eé]rico|caviar|trufa|electro|"
    r"televisor|smart\s*tv|oled|qled|refrigeradora|frigobar|lavadora|secadora|"
    r"cocina|horno|microondas|campana|terma|licuadora|cafetera|freidora|"
    r"aspiradora|aire\s+acondicionado|laptop|notebook|tablet|smartphone|"
    r"celular|consola|parlante|soundbar|impresora|monitor|colch[oó]n|cama|bicicleta)\b",
    re.IGNORECASE,
)
_LUXURY_OR_ELECTRO_TAXO_RE = re.compile(
    r"(?:vinos|licores|destilados|electro|tecnolog|c[oó]mputo|hogar|muebles|dormitorio)",
    re.IGNORECASE,
)


def classify_unit_price_anomaly(
    raw_name: str,
    selling_price: float,
    precio_por_unidad_base: float,
    medida_base: str | None,
    factor_base: float | None,
    unidades: int | None,
) -> tuple[str, str]:
    """Classifies an extreme unit-price row deterministically into root causes."""
    name = (raw_name or "").strip()
    fb = _positive_float(factor_base)
    unit_count = 1 if unidades is None else unidades

    if (
        _MG_DOSE_RE.search(name)
        and _MG_SUPPLEMENT_RE.search(name)
        and fb is not None
        and fb <= 0.005
    ):
        return (
            "bug_parser_dosis_mg",
            f"Dosis en mg de suplemento tomada como peso neto (factor_base={fb}, S/ {precio_por_unidad_base:.2f}/{medida_base or 'u'}).",
        )

    multipack_match = _MULTIPACK_RE.search(name)
    if multipack_match and fb is not None and fb <= 0.01 and unit_count == 1:
        return (
            "bug_parser_multipack",
            f"Multipack ({multipack_match.group(0)}) parseado con unidades=1 y factor_base={fb}.",
        )

    small_factor = fb is None or fb <= 0.01
    if (
        _TYPO_3785ML_RE.search(name)
        or _TYPO_175ML_RE.search(name)
        or (small_factor and _TYPO_1G_RE.search(name) and _TYPO_1G_FOOD_RE.search(name))
        or (small_factor and _TYPO_1ML_RE.search(name) and _TYPO_1ML_LIQUID_RE.search(name))
    ):
        return (
            "typo_unidad_retailer",
            f"Unidad de medida errónea de origen en título (escala x1000, selling_price=S/ {selling_price:.2f}).",
        )

    if (
        (_SMALL_SPICE_RE.search(name) and fb is not None and fb <= 0.005)
        or (_SMALL_COSMETIC_RE.search(name) and fb is not None and fb <= 0.05)
    ):
        return (
            "formato_pequeno_legitimo",
            f"Presentación concentrada/pequeña legítima (factor_base={fb} {medida_base or ''}).".strip(),
        )

    return (
        "precio_unitario_revision",
        f"Precio unitario extremo sin patrón automático conocido (S/ {precio_por_unidad_base:.2f}/{medida_base or 'u'}).",
    )


def classify_absolute_high_price(
    raw_name: str,
    departamento: str | None,
    category_path: str | None,
    selling_price: float,
    es_marketplace: bool | None,
) -> tuple[str, str]:
    """Classifies high absolute selling prices across marketplace and own-channel rows."""
    name = (raw_name or "").strip()
    taxo = f"{departamento or ''} {category_path or ''}".strip()

    if es_marketplace is True:
        if _FMCG_COTIDIANO_RE.search(name) and selling_price >= 500.0:
            return (
                "marketplace_absurdo",
                f"Producto de consumo masivo en marketplace con precio atípico (S/ {selling_price:.2f}).",
            )
        return (
            "marketplace_extremo",
            f"Precio elevado de vendedor marketplace (S/ {selling_price:.2f}).",
        )

    if _GROCERY_HYGIENE_TAXO_RE.search(taxo) and _BIG_NON_GROCERY_ITEM_RE.search(name):
        return (
            "mal_categorizado",
            f"Producto duradero/hogar ubicado dentro de '{departamento or category_path}'.",
        )

    if _LUXURY_OR_ELECTRO_ITEM_RE.search(name) or _LUXURY_OR_ELECTRO_TAXO_RE.search(taxo):
        return (
            "lujo_o_electro_legitimo",
            f"Licor de alta gama o electrohogar/hogar compatible con S/ {selling_price:.2f}.",
        )

    return (
        "canal_propio_revision",
        f"Precio elevado en canal propio sin patrón de lujo/electro ni mal categorizado (S/ {selling_price:.2f}).",
    )


UNIT_PRICE_ERROR_CAUSES: frozenset[str] = frozenset(
    {"typo_unidad_retailer", "bug_parser_multipack", "bug_parser_dosis_mg"}
)


def _date_range_iso(start_dt: str, end_dt: str) -> list[str]:
    start = date.fromisoformat(start_dt)
    end = date.fromisoformat(end_dt)
    if end < start:
        return []
    days = (end - start).days + 1
    return [(start + timedelta(days=offset)).isoformat() for offset in range(days)]


def _quantile_summary(values: list[float]) -> dict[str, float | int | None]:
    clean = sorted(num for val in values if (num := _positive_float(val)) is not None)
    n = len(clean)
    if n == 0:
        return {"n": 0, "p50": None, "p95": None, "p99": None, "max": None}
    return {
        "n": n,
        "p50": round(_linear_quantile(clean, 0.50), 4),
        "p95": round(_linear_quantile(clean, 0.95), 4),
        "p99": round(_linear_quantile(clean, 0.99), 4),
        "max": round(clean[-1], 4),
    }


def _query_cobertura(
    con: duckdb.DuckDBPyConnection, window_start: str, target_dt: str
) -> dict[str, Any]:
    rows = con.execute(
        """
        SELECT
            CAST(dt AS VARCHAR) AS dt,
            retailer,
            CASE
                WHEN es_marketplace IS NULL THEN 'desconocido'
                WHEN es_marketplace THEN 'marketplace'
                ELSE 'propio'
            END AS canal,
            CAST(COUNT(*) AS BIGINT) AS n_rows,
            CAST(COUNT(DISTINCT sku_id) AS BIGINT) AS n_skus
        FROM precios
        GROUP BY 1, 2, 3
        ORDER BY 1, 2, 3
        """
    ).fetchall()

    conteos_por_dt_retailer_canal: list[dict[str, Any]] = []
    fechas_set: set[str] = set()
    resumen_target_dt_canal: dict[str, int] = {
        "propio": 0,
        "marketplace": 0,
        "desconocido": 0,
    }
    resumen_target_dt_retailer_canal: list[dict[str, Any]] = []

    for dt_str, retailer, canal, n_rows, n_skus in rows:
        fechas_set.add(dt_str)
        item = {
            "dt": dt_str,
            "retailer": retailer,
            "canal": canal,
            "n_rows": int(n_rows),
            "n_skus": int(n_skus),
        }
        conteos_por_dt_retailer_canal.append(item)
        if dt_str == target_dt:
            resumen_target_dt_canal[canal] = resumen_target_dt_canal.get(canal, 0) + int(
                n_rows
            )
            resumen_target_dt_retailer_canal.append(
                {
                    "retailer": retailer,
                    "canal": canal,
                    "n_rows": int(n_rows),
                    "n_skus": int(n_skus),
                }
            )

    fechas_disponibles = sorted(fechas_set)
    fechas_ventana = [
        d for d in fechas_disponibles if window_start <= d <= target_dt
    ]
    esperadas_ventana = _date_range_iso(window_start, target_dt)
    huecos = [d for d in esperadas_ventana if d not in set(fechas_ventana)]

    return {
        "window_start": window_start,
        "target_dt": target_dt,
        "fechas_disponibles": fechas_disponibles,
        "fechas_ventana": fechas_ventana,
        "huecos": huecos,
        "conteos_por_dt_retailer_canal": conteos_por_dt_retailer_canal,
        "resumen_target_dt_canal": resumen_target_dt_canal,
        "resumen_target_dt_retailer_canal": resumen_target_dt_retailer_canal,
    }


def _query_absolutos(
    con: duckdb.DuckDBPyConnection, target_dt: str
) -> dict[str, Any]:
    summary_rows = con.execute(
        """
        SELECT
            CASE
                WHEN es_marketplace IS NULL THEN 'desconocido'
                WHEN es_marketplace THEN 'marketplace'
                ELSE 'propio'
            END AS canal,
            retailer,
            CAST(COUNT(*) AS BIGINT) AS total_con_precio,
            CAST(COUNT(*) FILTER (WHERE selling_price >= 500.0) AS BIGINT) AS ge_500,
            CAST(COUNT(*) FILTER (WHERE selling_price >= 1000.0) AS BIGINT) AS ge_1000,
            CAST(COUNT(*) FILTER (WHERE selling_price >= 3000.0) AS BIGINT) AS ge_3000,
            CAST(MAX(selling_price) AS DOUBLE) AS max_selling_price,
            CAST(MAX(list_price) AS DOUBLE) AS max_list_price,
            CAST(MAX(card_price) AS DOUBLE) AS max_card_price
        FROM precios
        WHERE dt = CAST(? AS DATE)
          AND selling_price IS NOT NULL
          AND selling_price > 0
        GROUP BY 1, 2
        ORDER BY 1, 2
        """,
        [target_dt],
    ).fetchall()

    resumen_canal_cadena = [
        {
            "canal": canal,
            "retailer": retailer,
            "total_con_precio": int(total),
            "ge_500": int(ge_500),
            "ge_1000": int(ge_1000),
            "ge_3000": int(ge_3000),
            "max_selling_price": _finite_float(max_sell),
            "max_list_price": _finite_float(max_list),
            "max_card_price": _finite_float(max_card),
        }
        for canal, retailer, total, ge_500, ge_1000, ge_3000, max_sell, max_list, max_card in summary_rows
    ]

    propio_rows = con.execute(
        """
        SELECT
            p.retailer,
            p.sku_id,
            pr.raw_name,
            p.departamento,
            COALESCE(p.category_path, pr.category_path) AS category_path,
            CAST(p.list_price AS DOUBLE) AS list_price,
            CAST(p.selling_price AS DOUBLE) AS selling_price,
            CAST(p.card_price AS DOUBLE) AS card_price,
            pr.product_url
        FROM precios p
        LEFT JOIN productos pr USING (retailer, sku_id)
        WHERE p.dt = CAST(? AS DATE)
          AND p.es_marketplace IS FALSE
          AND p.selling_price IS NOT NULL
          AND p.selling_price > 0
        ORDER BY p.retailer, p.departamento, p.sku_id
        """,
        [target_dt],
    ).fetchall()

    grouped_propio: dict[tuple[str, str | None], list[tuple[Any, ...]]] = {}
    for row in propio_rows:
        key = (row[0], row[3])
        grouped_propio.setdefault(key, []).append(row)

    propio_extremos: list[dict[str, Any]] = []
    propio_zmad_gt_3_5 = 0
    propio_por_causa: dict[str, int] = {}

    for (_retailer, _depto), group in grouped_propio.items():
        prices = [float(r[6]) for r in group]
        z_scores = modified_z_scores_log(prices)
        iqr_fence = iqr_upper_fence(prices, k=3.0)

        for row, z_mad in zip(group, z_scores):
            (
                retailer,
                sku_id,
                raw_name,
                departamento,
                category_path,
                list_price,
                selling_price,
                card_price,
                product_url,
            ) = row
            is_z_outlier = z_mad is not None and abs(z_mad) > 3.5
            if is_z_outlier:
                propio_zmad_gt_3_5 += 1
            if selling_price < 500.0 and not is_z_outlier:
                continue

            causa_code, explicacion = classify_absolute_high_price(
                raw_name=raw_name or "",
                departamento=departamento,
                category_path=category_path,
                selling_price=float(selling_price),
                es_marketplace=False,
            )
            propio_por_causa[causa_code] = propio_por_causa.get(causa_code, 0) + 1
            propio_extremos.append(
                {
                    "retailer": retailer,
                    "sku_id": sku_id,
                    "raw_name": raw_name,
                    "departamento": departamento,
                    "category_path": category_path,
                    "list_price": _finite_float(list_price),
                    "selling_price": float(selling_price),
                    "card_price": _finite_float(card_price),
                    "z_mad": round(z_mad, 4) if z_mad is not None else None,
                    "iqr_upper_fence": round(iqr_fence, 4)
                    if iqr_fence is not None
                    else None,
                    "causa_code": causa_code,
                    "explicacion": explicacion,
                    "product_url": product_url,
                }
            )

    propio_extremos.sort(
        key=lambda r: (-r["selling_price"], r["retailer"], r["sku_id"])
    )

    mkt_rows = con.execute(
        """
        SELECT
            p.retailer,
            p.sku_id,
            pr.raw_name,
            p.departamento,
            COALESCE(p.category_path, pr.category_path) AS category_path,
            CAST(p.list_price AS DOUBLE) AS list_price,
            CAST(p.selling_price AS DOUBLE) AS selling_price,
            CAST(p.card_price AS DOUBLE) AS card_price,
            p.seller_id,
            p.seller_name,
            pr.product_url
        FROM precios p
        LEFT JOIN productos pr USING (retailer, sku_id)
        WHERE p.dt = CAST(? AS DATE)
          AND p.es_marketplace IS TRUE
          AND p.selling_price IS NOT NULL
          AND p.selling_price >= 3000.0
        ORDER BY p.selling_price DESC, p.retailer, p.sku_id
        """,
        [target_dt],
    ).fetchall()

    marketplace_extremos: list[dict[str, Any]] = []
    marketplace_por_causa: dict[str, int] = {}
    for row in mkt_rows:
        (
            retailer,
            sku_id,
            raw_name,
            departamento,
            category_path,
            list_price,
            selling_price,
            card_price,
            seller_id,
            seller_name,
            product_url,
        ) = row
        causa_code, explicacion = classify_absolute_high_price(
            raw_name=raw_name or "",
            departamento=departamento,
            category_path=category_path,
            selling_price=float(selling_price),
            es_marketplace=True,
        )
        marketplace_por_causa[causa_code] = marketplace_por_causa.get(causa_code, 0) + 1
        marketplace_extremos.append(
            {
                "retailer": retailer,
                "sku_id": sku_id,
                "raw_name": raw_name,
                "departamento": departamento,
                "category_path": category_path,
                "list_price": _finite_float(list_price),
                "selling_price": float(selling_price),
                "card_price": _finite_float(card_price),
                "seller_id": seller_id,
                "seller_name": seller_name,
                "causa_code": causa_code,
                "explicacion": explicacion,
                "product_url": product_url,
            }
        )

    return {
        "resumen_canal_cadena": resumen_canal_cadena,
        "propio_zmad_gt_3_5": propio_zmad_gt_3_5,
        "propio_por_causa": propio_por_causa,
        "propio_extremos": propio_extremos,
        "marketplace_por_causa": marketplace_por_causa,
        "marketplace_extremos": marketplace_extremos,
    }


def _query_precio_unitario(
    con: duckdb.DuckDBPyConnection, target_dt: str
) -> dict[str, Any]:
    pu_rows = con.execute(
        """
        SELECT
            pu.retailer,
            pu.sku_id,
            pr.raw_name,
            pu.departamento,
            CAST(pu.selling_price AS DOUBLE) AS selling_price,
            CAST(pu.list_price AS DOUBLE) AS list_price,
            CAST(pu.card_price AS DOUBLE) AS card_price,
            CAST(pu.precio_por_unidad_base AS DOUBLE) AS precio_por_unidad_base,
            pu.medida_base,
            CAST(pu.factor_base AS DOUBLE) AS factor_base,
            CAST(pu.unidades AS BIGINT) AS unidades,
            CAST(pr.unit_multiplier AS DOUBLE) AS unit_multiplier,
            pr.product_url
        FROM precio_unitario pu
        LEFT JOIN productos pr USING (retailer, sku_id)
        WHERE pu.dt = CAST(? AS DATE)
          AND pu.es_marketplace IS FALSE
          AND pu.precio_por_unidad_base IS NOT NULL
          AND pu.precio_por_unidad_base > 0
        ORDER BY pu.precio_por_unidad_base DESC, pu.retailer, pu.sku_id
        """,
        [target_dt],
    ).fetchall()

    extremos: list[dict[str, Any]] = []
    resumen_causa_ret: dict[tuple[str, str], list[float]] = {}
    resumen_por_causa: dict[str, int] = {}
    values_by_unit_all: dict[str, list[float]] = {}
    values_by_unit_clean: dict[str, list[float]] = {}
    excluded_total = 0

    for row in pu_rows:
        (
            retailer,
            sku_id,
            raw_name,
            departamento,
            selling_price,
            list_price,
            card_price,
            ppu,
            medida_base,
            factor_base,
            unidades,
            unit_multiplier,
            product_url,
        ) = row
        unit_key = medida_base or "desconocida"
        ppu_f = float(ppu)
        values_by_unit_all.setdefault(unit_key, []).append(ppu_f)

        is_error_excluded = False
        if ppu_f >= 500.0:
            causa_code, explicacion = classify_unit_price_anomaly(
                raw_name=raw_name or "",
                selling_price=float(selling_price),
                precio_por_unidad_base=ppu_f,
                medida_base=medida_base,
                factor_base=_finite_float(factor_base),
                unidades=int(unidades) if unidades is not None else None,
            )
            resumen_por_causa[causa_code] = resumen_por_causa.get(causa_code, 0) + 1
            resumen_causa_ret.setdefault((causa_code, retailer), []).append(ppu_f)
            extremos.append(
                {
                    "retailer": retailer,
                    "sku_id": sku_id,
                    "raw_name": raw_name,
                    "departamento": departamento,
                    "selling_price": float(selling_price),
                    "list_price": _finite_float(list_price),
                    "card_price": _finite_float(card_price),
                    "precio_por_unidad_base": ppu_f,
                    "medida_base": medida_base,
                    "factor_base": _finite_float(factor_base),
                    "unidades": int(unidades) if unidades is not None else None,
                    "unit_multiplier": _finite_float(unit_multiplier),
                    "causa_code": causa_code,
                    "explicacion": explicacion,
                    "product_url": product_url,
                }
            )
            if causa_code in UNIT_PRICE_ERROR_CAUSES:
                is_error_excluded = True
                excluded_total += 1

        if not is_error_excluded:
            values_by_unit_clean.setdefault(unit_key, []).append(ppu_f)

    resumen_causa_retailer = [
        {
            "causa_code": causa_code,
            "retailer": retailer,
            "n_skus": len(vals),
            "p50_ppu": round(statistics.median(vals), 4),
            "max_ppu": round(max(vals), 4),
        }
        for (causa_code, retailer), vals in sorted(resumen_causa_ret.items())
    ]

    por_medida_base: dict[str, dict[str, Any]] = {}
    for unit_key in sorted(values_by_unit_all):
        all_vals = values_by_unit_all[unit_key]
        clean_vals = values_by_unit_clean.get(unit_key, [])
        por_medida_base[unit_key] = {
            "antes": _quantile_summary(all_vals),
            "despues": _quantile_summary(clean_vals),
            "n_excluidos": len(all_vals) - len(clean_vals),
        }

    eq_rows = con.execute(
        """
        SELECT
            eq.group_code,
            eq.group_description,
            eq.medida_base,
            eq.retailer,
            eq.sku_id,
            COALESCE(pr.raw_name, eq.descripcion_canonica) AS raw_name,
            CAST(eq.selling_price AS DOUBLE) AS selling_price,
            CAST(eq.precio_por_unidad_base AS DOUBLE) AS precio_por_unidad_base,
            CAST(f.factor_base AS DOUBLE) AS factor_base,
            CAST(f.unidades AS BIGINT) AS unidades,
            pr.product_url
        FROM equivalentes eq
        LEFT JOIN productos pr USING (retailer, sku_id)
        LEFT JOIN fichas f USING (retailer, sku_id)
        WHERE eq.dt = CAST(? AS DATE)
          AND eq.precio_por_unidad_base IS NOT NULL
          AND eq.precio_por_unidad_base > 0
          AND eq.medida_base IS NOT NULL
        ORDER BY eq.group_code, eq.medida_base, eq.retailer, eq.sku_id
        """,
        [target_dt],
    ).fetchall()

    # Never mix medida_base when computing MAD within equivalentes groups.
    grouped_eq: dict[tuple[str, str], list[tuple[Any, ...]]] = {}
    for row in eq_rows:
        grouped_eq.setdefault((row[0], row[2]), []).append(row)

    equivalentes_outliers: list[dict[str, Any]] = []
    for (group_code, medida_base), group in grouped_eq.items():
        ppus = [float(r[7]) for r in group]
        z_scores = modified_z_scores_log(ppus)
        iqr_fence = iqr_upper_fence(ppus, k=3.0)
        for row, z_mad in zip(group, z_scores):
            if z_mad is None or abs(z_mad) <= 3.5:
                continue
            (
                _gc,
                group_description,
                _mb,
                retailer,
                sku_id,
                raw_name,
                selling_price,
                ppu_val,
                factor_base,
                unidades,
                product_url,
            ) = row
            causa_code, explicacion = classify_unit_price_anomaly(
                raw_name=raw_name or "",
                selling_price=float(selling_price),
                precio_por_unidad_base=float(ppu_val),
                medida_base=medida_base,
                factor_base=_finite_float(factor_base),
                unidades=int(unidades) if unidades is not None else None,
            )
            equivalentes_outliers.append(
                {
                    "group_code": group_code,
                    "group_description": group_description,
                    "medida_base": medida_base,
                    "retailer": retailer,
                    "sku_id": sku_id,
                    "raw_name": raw_name,
                    "selling_price": float(selling_price),
                    "precio_por_unidad_base": float(ppu_val),
                    "z_mad": round(z_mad, 4),
                    "iqr_upper_fence": round(iqr_fence, 4)
                    if iqr_fence is not None
                    else None,
                    "causa_code": causa_code,
                    "explicacion": explicacion,
                    "product_url": product_url,
                }
            )

    equivalentes_outliers.sort(
        key=lambda r: (-abs(r["z_mad"]), r["group_code"], r["retailer"], r["sku_id"])
    )

    return {
        "n_validos": len(pu_rows),
        "n_ge_500": len(extremos),
        "resumen_por_causa": resumen_por_causa,
        "resumen_por_causa_retailer": resumen_causa_retailer,
        "extremos": extremos,
        "equivalentes_outliers": equivalentes_outliers,
        "sensibilidad": {
            "por_medida_base": por_medida_base,
            "n_excluidos_total": excluded_total,
        },
    }


def _query_al_peso(
    con: duckdb.DuckDBPyConnection, target_dt: str
) -> dict[str, Any]:
    group_rows = con.execute(
        """
        SELECT
            p.retailer,
            pr.measurement_unit,
            CAST(pr.unit_multiplier AS DOUBLE) AS unit_multiplier,
            CAST(COUNT(*) AS BIGINT) AS n_skus,
            CAST(COUNT(*) FILTER (WHERE COALESCE(f.al_peso, false)) AS BIGINT) AS n_fichas_al_peso,
            CAST(COUNT(*) FILTER (
                WHERE f.factor_base IS NOT NULL
                  AND ABS(f.factor_base - pr.unit_multiplier) <= 1e-6
            ) AS BIGINT) AS n_factor_match_multiplier,
            CAST(COUNT(*) FILTER (
                WHERE f.factor_base IS NOT NULL
                  AND ABS(f.factor_base - 1.0) <= 1e-6
            ) AS BIGINT) AS n_factor_1,
            CAST(MIN(p.selling_price) AS DOUBLE) AS min_selling_price,
            CAST(QUANTILE_CONT(p.selling_price, 0.25) AS DOUBLE) AS p25_selling_price,
            CAST(QUANTILE_CONT(p.selling_price, 0.50) AS DOUBLE) AS p50_selling_price,
            CAST(QUANTILE_CONT(p.selling_price, 0.75) AS DOUBLE) AS p75_selling_price,
            CAST(MAX(p.selling_price) AS DOUBLE) AS max_selling_price
        FROM precios p
        JOIN productos pr USING (retailer, sku_id)
        LEFT JOIN fichas f USING (retailer, sku_id)
        WHERE p.dt = CAST(? AS DATE)
          AND p.es_marketplace IS FALSE
          AND p.selling_price IS NOT NULL
          AND p.selling_price > 0
          AND pr.unit_multiplier IS NOT NULL
          AND pr.unit_multiplier != 1.0
        GROUP BY p.retailer, pr.measurement_unit, pr.unit_multiplier
        ORDER BY n_skus DESC, p.retailer, pr.unit_multiplier
        """,
        [target_dt],
    ).fetchall()

    grupos = [
        {
            "retailer": retailer,
            "measurement_unit": mu,
            "unit_multiplier": float(mult),
            "n_skus": int(n_skus),
            "n_fichas_al_peso": int(n_al_peso),
            "n_factor_match_multiplier": int(n_match),
            "n_factor_1": int(n_fac1),
            "min_selling_price": round(float(min_p), 4),
            "p25_selling_price": round(float(p25_p), 4),
            "p50_selling_price": round(float(p50_p), 4),
            "p75_selling_price": round(float(p75_p), 4),
            "max_selling_price": round(float(max_p), 4),
        }
        for (
            retailer,
            mu,
            mult,
            n_skus,
            n_al_peso,
            n_match,
            n_fac1,
            min_p,
            p25_p,
            p50_p,
            p75_p,
            max_p,
        ) in group_rows
    ]

    sku_rows = con.execute(
        """
        SELECT
            p.retailer,
            p.sku_id,
            pr.raw_name,
            p.departamento,
            CAST(p.list_price AS DOUBLE) AS list_price,
            CAST(p.selling_price AS DOUBLE) AS selling_price,
            CAST(p.card_price AS DOUBLE) AS card_price,
            pr.measurement_unit,
            CAST(pr.unit_multiplier AS DOUBLE) AS unit_multiplier,
            COALESCE(f.al_peso, false) AS al_peso,
            CAST(f.factor_base AS DOUBLE) AS factor_base,
            f.medida_base,
            CAST(pu.precio_por_unidad_base AS DOUBLE) AS precio_por_unidad_base,
            pr.product_url
        FROM precios p
        JOIN productos pr USING (retailer, sku_id)
        LEFT JOIN fichas f USING (retailer, sku_id)
        LEFT JOIN precio_unitario pu
          ON pu.dt = p.dt AND pu.retailer = p.retailer AND pu.sku_id = p.sku_id
        WHERE p.dt = CAST(? AS DATE)
          AND p.es_marketplace IS FALSE
          AND p.selling_price IS NOT NULL
          AND p.selling_price > 0
          AND pr.unit_multiplier IS NOT NULL
          AND pr.unit_multiplier != 1.0
        ORDER BY p.retailer, pr.unit_multiplier, p.sku_id
        """,
        [target_dt],
    ).fetchall()

    skus = [
        {
            "retailer": retailer,
            "sku_id": sku_id,
            "raw_name": raw_name,
            "departamento": departamento,
            "list_price": _finite_float(list_price),
            "selling_price": float(selling_price),
            "card_price": _finite_float(card_price),
            "measurement_unit": mu,
            "unit_multiplier": float(mult),
            "al_peso": bool(al_peso),
            "factor_base": _finite_float(factor_base),
            "medida_base": medida_base,
            "precio_por_unidad_base": _finite_float(ppu),
            "product_url": product_url,
        }
        for (
            retailer,
            sku_id,
            raw_name,
            departamento,
            list_price,
            selling_price,
            card_price,
            mu,
            mult,
            al_peso,
            factor_base,
            medida_base,
            ppu,
            product_url,
        ) in sku_rows
    ]

    por_retailer: dict[str, int] = {}
    for g in grupos:
        por_retailer[g["retailer"]] = por_retailer.get(g["retailer"], 0) + g["n_skus"]

    return {
        "total_skus": sum(g["n_skus"] for g in grupos),
        "n_fichas_al_peso": sum(g["n_fichas_al_peso"] for g in grupos),
        "n_factor_match_multiplier": sum(
            g["n_factor_match_multiplier"] for g in grupos
        ),
        "n_factor_1": sum(g["n_factor_1"] for g in grupos),
        "por_retailer": por_retailer,
        "grupos": grupos,
        "skus": skus,
    }


def _query_dinamica_y_brechas(
    con: duckdb.DuckDBPyConnection,
    window_start: str,
    target_dt: str,
    baseline_start: str = "2026-11-15",
) -> dict[str, Any]:
    jump_rows = con.execute(
        """
        WITH win_stats AS (
            SELECT
                retailer,
                sku_id,
                CAST(COUNT(*) AS BIGINT) AS n_obs_ventana,
                CAST(MIN(selling_price) AS DOUBLE) AS min_price,
                CAST(MAX(selling_price) AS DOUBLE) AS max_price,
                arg_min(CAST(dt AS VARCHAR), selling_price) AS min_dt,
                arg_max(CAST(dt AS VARCHAR), selling_price) AS max_dt,
                CAST(MAX(CASE WHEN dt = CAST(? AS DATE) THEN selling_price END) AS DOUBLE) AS selling_price_target_dt,
                CAST(MAX(CASE WHEN dt = CAST(? AS DATE) THEN list_price END) AS DOUBLE) AS list_price_target_dt,
                CAST(MAX(CASE WHEN dt = CAST(? AS DATE) THEN card_price END) AS DOUBLE) AS card_price_target_dt,
                MAX(CASE WHEN dt = CAST(? AS DATE) THEN departamento END) AS departamento_target_dt,
                BOOL_OR(dt = CAST(? AS DATE)) AS activo_target_dt
            FROM precios
            WHERE dt BETWEEN CAST(? AS DATE) AND CAST(? AS DATE)
              AND es_marketplace IS FALSE
              AND selling_price IS NOT NULL
              AND selling_price > 0
            GROUP BY retailer, sku_id
            HAVING COUNT(*) >= 2
               AND MAX(selling_price) / MIN(selling_price) >= 2.0
        ),
        hist_stats AS (
            SELECT
                retailer,
                sku_id,
                CAST(COUNT(*) AS BIGINT) AS n_obs_hist,
                CAST(MEDIAN(selling_price) AS DOUBLE) AS mediana_historica,
                CAST(MEDIAN(CASE WHEN dt < CAST(? AS DATE) THEN selling_price END) AS DOUBLE) AS mediana_previa
            FROM precios
            WHERE dt BETWEEN CAST(? AS DATE) AND CAST(? AS DATE)
              AND es_marketplace IS FALSE
              AND selling_price IS NOT NULL
              AND selling_price > 0
            GROUP BY retailer, sku_id
        )
        SELECT
            w.retailer,
            w.sku_id,
            pr.raw_name,
            COALESCE(w.departamento_target_dt, pr.category_path) AS departamento,
            w.n_obs_ventana,
            w.min_price,
            w.max_price,
            w.min_dt,
            w.max_dt,
            CAST(w.max_price / w.min_price AS DOUBLE) AS ratio_max_min,
            w.activo_target_dt,
            w.selling_price_target_dt,
            w.list_price_target_dt,
            w.card_price_target_dt,
            h.n_obs_hist,
            h.mediana_historica,
            h.mediana_previa,
            CAST(pr.unit_multiplier AS DOUBLE) AS unit_multiplier,
            pr.product_url
        FROM win_stats w
        LEFT JOIN hist_stats h USING (retailer, sku_id)
        LEFT JOIN productos pr USING (retailer, sku_id)
        ORDER BY ratio_max_min DESC, w.retailer, w.sku_id
        """,
        [
            target_dt,
            target_dt,
            target_dt,
            target_dt,
            target_dt,
            window_start,
            target_dt,
            window_start,
            baseline_start,
            target_dt,
        ],
    ).fetchall()

    saltos_temporales: list[dict[str, Any]] = []
    for row in jump_rows:
        (
            retailer,
            sku_id,
            raw_name,
            departamento,
            n_obs_ventana,
            min_price,
            max_price,
            min_dt,
            max_dt,
            ratio_max_min,
            activo_target_dt,
            sell_target,
            list_target,
            card_target,
            n_obs_hist,
            med_hist,
            med_prev,
            unit_multiplier,
            product_url,
        ) = row
        med_hist_f = _positive_float(med_hist)
        sell_target_f = _positive_float(sell_target)
        saltos_temporales.append(
            {
                "retailer": retailer,
                "sku_id": sku_id,
                "raw_name": raw_name,
                "departamento": departamento,
                "n_obs_ventana": int(n_obs_ventana),
                "min_price": float(min_price),
                "max_price": float(max_price),
                "min_dt": min_dt,
                "max_dt": max_dt,
                "ratio_max_min": round(float(ratio_max_min), 4),
                "activo_target_dt": bool(activo_target_dt),
                "selling_price_target_dt": sell_target_f,
                "list_price_target_dt": _finite_float(list_target),
                "card_price_target_dt": _finite_float(card_target),
                "n_obs_hist": int(n_obs_hist) if n_obs_hist is not None else 0,
                "mediana_historica": round(med_hist_f, 4)
                if med_hist_f is not None
                else None,
                "mediana_previa": _positive_float(med_prev),
                "ratio_max_vs_mediana_hist": round(float(max_price) / med_hist_f, 4)
                if med_hist_f is not None
                else None,
                "ratio_target_vs_mediana_hist": round(sell_target_f / med_hist_f, 4)
                if (sell_target_f is not None and med_hist_f is not None)
                else None,
                "unit_multiplier": _finite_float(unit_multiplier),
                "product_url": product_url,
            }
        )

    mp_rows = con.execute(
        """
        SELECT
            trade_item_id,
            marca_norm,
            descripcion_canonica,
            CAST(n_tiendas AS BIGINT) AS n_tiendas,
            CAST(n_skus AS BIGINT) AS n_skus,
            tiendas,
            CAST(precio_min AS DOUBLE) AS precio_min,
            CAST(precio_max AS DOUBLE) AS precio_max,
            CAST(brecha_pct AS DOUBLE) AS brecha_pct
        FROM mismo_producto
        WHERE dt = CAST(? AS DATE)
          AND precio_min IS NOT NULL
          AND precio_min > 0
          AND precio_max / precio_min > 2.0
        ORDER BY (precio_max / precio_min) DESC, trade_item_id
        """,
        [target_dt],
    ).fetchall()

    detail_rows = con.execute(
        """
        WITH mp_gaps AS (
            SELECT trade_item_id
            FROM mismo_producto
            WHERE dt = CAST(? AS DATE)
              AND precio_min IS NOT NULL
              AND precio_min > 0
              AND precio_max / precio_min > 2.0
        ),
        per_ret AS (
            SELECT
                b.trade_item_id,
                p.retailer,
                p.sku_id,
                pr.raw_name,
                p.departamento,
                CAST(p.list_price AS DOUBLE) AS list_price,
                CAST(p.selling_price AS DOUBLE) AS selling_price,
                CAST(p.card_price AS DOUBLE) AS card_price,
                CAST(pr.unit_multiplier AS DOUBLE) AS unit_multiplier,
                pr.product_url,
                ROW_NUMBER() OVER (
                    PARTITION BY b.trade_item_id, p.retailer
                    ORDER BY p.selling_price ASC, p.sku_id ASC
                ) AS rn
            FROM mp_gaps g
            JOIN bridge_sku_trade_item b ON b.trade_item_id = g.trade_item_id
            JOIN precios p ON p.retailer = b.retailer AND p.sku_id = b.sku_id
            LEFT JOIN productos pr ON pr.retailer = p.retailer AND pr.sku_id = p.sku_id
            WHERE p.dt = CAST(? AS DATE)
              AND p.es_marketplace IS FALSE
              AND p.selling_price IS NOT NULL
              AND p.selling_price > 0
        )
        SELECT
            trade_item_id,
            retailer,
            sku_id,
            raw_name,
            departamento,
            list_price,
            selling_price,
            card_price,
            unit_multiplier,
            product_url
        FROM per_ret
        WHERE rn = 1
        ORDER BY trade_item_id, selling_price ASC, retailer
        """,
        [target_dt, target_dt],
    ).fetchall()

    details_by_ti: dict[str, list[dict[str, Any]]] = {}
    for (
        ti_id,
        retailer,
        sku_id,
        raw_name,
        departamento,
        list_price,
        selling_price,
        card_price,
        unit_multiplier,
        product_url,
    ) in detail_rows:
        details_by_ti.setdefault(ti_id, []).append(
            {
                "retailer": retailer,
                "sku_id": sku_id,
                "raw_name": raw_name,
                "departamento": departamento,
                "list_price": _finite_float(list_price),
                "selling_price": float(selling_price),
                "card_price": _finite_float(card_price),
                "unit_multiplier": _finite_float(unit_multiplier),
                "product_url": product_url,
            }
        )

    brechas_mismo_producto = [
        {
            "trade_item_id": ti_id,
            "marca_norm": marca_norm,
            "descripcion_canonica": desc_canonica,
            "n_tiendas": int(n_tiendas),
            "n_skus": int(n_skus),
            "tiendas": list(tiendas) if tiendas is not None else [],
            "precio_min": float(p_min),
            "precio_max": float(p_max),
            "brecha_pct": _finite_float(brecha_pct),
            "ratio_max_min": round(float(p_max) / float(p_min), 4),
            "tiendas_detalle": details_by_ti.get(ti_id, []),
        }
        for (
            ti_id,
            marca_norm,
            desc_canonica,
            n_tiendas,
            n_skus,
            tiendas,
            p_min,
            p_max,
            brecha_pct,
        ) in mp_rows
    ]

    ofertas_rows = con.execute(
        """
        SELECT
            CAST(dt AS VARCHAR) AS dt,
            CAST(COUNT(*) AS BIGINT) AS total_filas,
            CAST(COUNT(*) FILTER (WHERE n_obs_30d >= 10) AS BIGINT) AS n_obs_30d_ge_10,
            CAST(COUNT(*) FILTER (WHERE COALESCE(es_descuento_ficticio, false)) AS BIGINT) AS n_descuento_ficticio
        FROM auditoria_ofertas_30d
        WHERE dt BETWEEN CAST(? AS DATE) AND CAST(? AS DATE)
        GROUP BY dt
        ORDER BY dt
        """,
        [baseline_start, target_dt],
    ).fetchall()

    ofertas_30d_diario = [
        {
            "dt": dt_str,
            "total_filas": int(total),
            "n_obs_30d_ge_10": int(n_ge_10),
            "n_descuento_ficticio": int(n_fict),
            "pct_descuento_ficticio": round(100.0 * int(n_fict) / int(total), 4)
            if total > 0
            else 0.0,
        }
        for dt_str, total, n_ge_10, n_fict in ofertas_rows
    ]

    return {
        "baseline_start": baseline_start,
        "saltos_temporales": saltos_temporales,
        "brechas_mismo_producto": brechas_mismo_producto,
        "ofertas_30d_diario": ofertas_30d_diario,
    }


def _build_cifras(
    cobertura: dict[str, Any],
    absolutos: dict[str, Any],
    precio_unitario: dict[str, Any],
    al_peso: dict[str, Any],
    dinamica_y_brechas: dict[str, Any],
    target_dt: str,
) -> dict[str, int | float | str | bool]:
    cifras: dict[str, int | float | str | bool] = {}

    target_canal = cobertura["resumen_target_dt_canal"]
    cifras["cobertura_total_fechas"] = len(cobertura["fechas_disponibles"])
    cifras["cobertura_fechas_ventana"] = len(cobertura["fechas_ventana"])
    cifras["cobertura_huecos_ventana"] = len(cobertura["huecos"])
    cifras["cobertura_target_propio"] = target_canal.get("propio", 0)
    cifras["cobertura_target_marketplace"] = target_canal.get("marketplace", 0)
    cifras["cobertura_target_desconocido"] = target_canal.get("desconocido", 0)
    cifras["cobertura_target_skus_total"] = sum(target_canal.values())

    for row in cobertura["resumen_target_dt_retailer_canal"]:
        key = f"cobertura_target_{row['retailer']}_{row['canal']}"
        cifras[key] = row["n_rows"]

    propio_ge_500 = 0
    propio_ge_1000 = 0
    propio_ge_3000 = 0
    mkt_ge_500 = 0
    mkt_ge_1000 = 0
    mkt_ge_3000 = 0
    for row in absolutos["resumen_canal_cadena"]:
        if row["canal"] == "propio":
            propio_ge_500 += row["ge_500"]
            propio_ge_1000 += row["ge_1000"]
            propio_ge_3000 += row["ge_3000"]
        elif row["canal"] == "marketplace":
            mkt_ge_500 += row["ge_500"]
            mkt_ge_1000 += row["ge_1000"]
            mkt_ge_3000 += row["ge_3000"]

    cifras["absolutos_propio_ge_500"] = propio_ge_500
    cifras["absolutos_propio_ge_1000"] = propio_ge_1000
    cifras["absolutos_propio_ge_3000"] = propio_ge_3000
    cifras["absolutos_propio_zmad_gt_3_5"] = absolutos["propio_zmad_gt_3_5"]
    cifras["absolutos_propio_extremos_total"] = len(absolutos["propio_extremos"])
    for causa in (
        "mal_categorizado",
        "lujo_o_electro_legitimo",
        "canal_propio_revision",
    ):
        cifras[f"absolutos_propio_causa_{causa}"] = absolutos["propio_por_causa"].get(
            causa, 0
        )

    cifras["absolutos_marketplace_ge_500"] = mkt_ge_500
    cifras["absolutos_marketplace_ge_1000"] = mkt_ge_1000
    cifras["absolutos_marketplace_ge_3000"] = mkt_ge_3000
    for causa in ("marketplace_absurdo", "marketplace_extremo"):
        cifras[f"absolutos_marketplace_causa_{causa}"] = absolutos[
            "marketplace_por_causa"
        ].get(causa, 0)

    cifras["pu_propio_validos"] = precio_unitario["n_validos"]
    cifras["pu_propio_ge_500"] = precio_unitario["n_ge_500"]
    for causa in (
        "typo_unidad_retailer",
        "bug_parser_multipack",
        "bug_parser_dosis_mg",
        "formato_pequeno_legitimo",
        "precio_unitario_revision",
    ):
        cifras[f"pu_causa_{causa}"] = precio_unitario["resumen_por_causa"].get(causa, 0)
    cifras["pu_equivalentes_outliers"] = len(precio_unitario["equivalentes_outliers"])
    cifras["pu_sensibilidad_n_excluidos_total"] = precio_unitario["sensibilidad"][
        "n_excluidos_total"
    ]

    for medida, sens in precio_unitario["sensibilidad"]["por_medida_base"].items():
        cifras[f"pu_sensibilidad_{medida}_n_excluidos"] = sens["n_excluidos"]
        for stage in ("antes", "despues"):
            cifras[f"pu_sensibilidad_{medida}_n_{stage}"] = sens[stage]["n"]
            for metric in ("p50", "p95", "p99", "max"):
                val = sens[stage][metric]
                if val is not None:
                    cifras[f"pu_sensibilidad_{medida}_{metric}_{stage}"] = val

    cifras["al_peso_total_skus"] = al_peso["total_skus"]
    cifras["al_peso_grupos"] = len(al_peso["grupos"])
    cifras["al_peso_fichas_true"] = al_peso["n_fichas_al_peso"]
    cifras["al_peso_factor_match_multiplier"] = al_peso["n_factor_match_multiplier"]
    cifras["al_peso_factor_1"] = al_peso["n_factor_1"]

    saltos = dinamica_y_brechas["saltos_temporales"]
    cifras["dinamica_saltos_2x_ventana"] = len(saltos)
    cifras["dinamica_saltos_2x_activos_hoy"] = sum(
        1 for s in saltos if s["activo_target_dt"]
    )
    cifras["brechas_mismo_producto_gt_2x"] = len(
        dinamica_y_brechas["brechas_mismo_producto"]
    )

    ofertas_target = next(
        (
            r
            for r in dinamica_y_brechas["ofertas_30d_diario"]
            if r["dt"] == target_dt
        ),
        None,
    )
    cifras["ofertas_30d_target_total"] = (
        ofertas_target["total_filas"] if ofertas_target else 0
    )
    cifras["ofertas_30d_target_n_obs_ge_10"] = (
        ofertas_target["n_obs_30d_ge_10"] if ofertas_target else 0
    )
    cifras["ofertas_30d_target_ficticias"] = (
        ofertas_target["n_descuento_ficticio"] if ofertas_target else 0
    )
    return cifras


def run_duckdb_forensics(
    con: duckdb.DuckDBPyConnection,
    window_start: str = "2026-11-26",
    target_dt: str = "2026-12-01",
) -> dict[str, Any]:
    """Runs read-only DuckDB forensic queries across all 5 audit axes."""
    cobertura = _query_cobertura(con, window_start=window_start, target_dt=target_dt)
    absolutos = _query_absolutos(con, target_dt=target_dt)
    precio_unitario = _query_precio_unitario(con, target_dt=target_dt)
    al_peso = _query_al_peso(con, target_dt=target_dt)
    dinamica_y_brechas = _query_dinamica_y_brechas(
        con, window_start=window_start, target_dt=target_dt
    )
    cifras = _build_cifras(
        cobertura=cobertura,
        absolutos=absolutos,
        precio_unitario=precio_unitario,
        al_peso=al_peso,
        dinamica_y_brechas=dinamica_y_brechas,
        target_dt=target_dt,
    )
    return {
        "cobertura": cobertura,
        "absolutos": absolutos,
        "precio_unitario": precio_unitario,
        "al_peso": al_peso,
        "dinamica_y_brechas": dinamica_y_brechas,
        "cifras": cifras,
    }
