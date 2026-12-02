from __future__ import annotations

from dataclasses import dataclass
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
