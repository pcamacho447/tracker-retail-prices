"""Quality Gates G1-G10 for serving-exporter snapshots."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import sqlite3
from typing import Any

from serving_exporter.config import QualityGateConfig


class QualityGateError(RuntimeError):
    """Raised when one or more hard quality gates fail."""


@dataclass(frozen=True)
class GateCheckResult:
    name: str
    passed: bool
    detail: str


def _check_sqlite_immutable(db_path: Path) -> tuple[bool, str]:
    if not db_path.exists():
        return False, f"missing {db_path.name}"
    for suffix in ("-wal", "-shm", "-journal"):
        sidecar = Path(f"{db_path}{suffix}")
        if sidecar.exists():
            return False, f"unexpected sidecar {sidecar.name}"
    try:
        con = sqlite3.connect(f"file:{db_path.resolve()}?mode=ro&immutable=1", uri=True)
        try:
            qc = con.execute("PRAGMA quick_check;").fetchone()
            jm = con.execute("PRAGMA journal_mode;").fetchone()
            if not qc or qc[0] != "ok":
                return False, f"quick_check={qc}"
            if not jm or str(jm[0]).lower() != "delete":
                return False, f"journal_mode={jm}"
        finally:
            con.close()
    except sqlite3.Error as exc:
        return False, f"ro+immutable open failed: {exc}"
    return True, "ok"


def run_quality_gates(
    tmp_dir: Path,
    manifest: dict[str, Any],
    *,
    gates_cfg: QualityGateConfig,
    prev_manifest_path: Path | None = None,
) -> list[GateCheckResult]:
    """Runs G1-G10 against the staged SQLite files and manifest."""
    checks: list[GateCheckResult] = []
    counts = manifest["counts"]
    offers_by_r: dict[str, int] = counts["offers_by_retailer"]

    # G1: All required retailers present
    missing_r = [r for r in gates_cfg.required_retailers if offers_by_r.get(r, 0) <= 0]
    checks.append(
        GateCheckResult(
            name="G1_RETAILERS_PRESENT",
            passed=(len(missing_r) == 0),
            detail="all 4 present" if not missing_r else f"missing={missing_r}",
        )
    )

    # G2: Minimum offers per retailer
    low_r = [
        f"{r}:{offers_by_r.get(r, 0)}<{min_c}"
        for r, min_c in gates_cfg.min_offers_per_retailer.items()
        if offers_by_r.get(r, 0) < min_c
    ]
    checks.append(
        GateCheckResult(
            name="G2_MIN_OFFERS_PER_RETAILER",
            passed=(len(low_r) == 0),
            detail="ok" if not low_r else ", ".join(low_r),
        )
    )

    # G3: Minimum trade_items and comparable_2plus
    ti_cnt = int(counts["trade_items"])
    comp2_cnt = int(counts["comparable_2plus"])
    g3_ok = ti_cnt >= gates_cfg.min_trade_items and comp2_cnt >= gates_cfg.min_comparable_2plus
    checks.append(
        GateCheckResult(
            name="G3_MIN_TRADE_ITEMS",
            passed=g3_ok,
            detail=f"trade_items={ti_cnt}, comparable_2plus={comp2_cnt}",
        )
    )

    # G4: Max day-over-day drop vs previous current/manifest.json
    g4_ok = True
    g4_detail = "no previous snapshot"
    if prev_manifest_path is not None and prev_manifest_path.exists():
        try:
            prev = json.loads(prev_manifest_path.read_text(encoding="utf-8"))
            prev_ti = int(prev.get("counts", {}).get("trade_items", 0))
            if prev_ti > 0:
                drop = (prev_ti - ti_cnt) / prev_ti
                if drop > gates_cfg.max_dod_drop_rate:
                    g4_ok = False
                g4_detail = f"dod_drop={drop:.4f} (prev={prev_ti}, curr={ti_cnt})"
        except Exception as exc:
            g4_detail = f"skipped prev read ({exc})"
    checks.append(GateCheckResult(name="G4_MAX_DAY_OVER_DAY_DROP", passed=g4_ok, detail=g4_detail))

    cat_con = sqlite3.connect(f"file:{(tmp_dir / 'catalog.sqlite').resolve()}?mode=ro", uri=True)
    hist_con = sqlite3.connect(f"file:{(tmp_dir / 'history.sqlite').resolve()}?mode=ro", uri=True)
    bask_con = sqlite3.connect(f"file:{(tmp_dir / 'basket.sqlite').resolve()}?mode=ro", uri=True)
    try:
        # G5: Image coverage >= min_image_coverage per retailer
        img_rows = cat_con.execute(
            """
            SELECT retailer,
                   COUNT(*) AS tot,
                   SUM(CASE WHEN image_url IS NOT NULL AND trim(image_url) <> '' THEN 1 ELSE 0 END) AS with_img
            FROM offers
            GROUP BY retailer
            """
        ).fetchall()
        bad_img = [
            f"{r}:{w}/{t}"
            for r, t, w in img_rows
            if t > 0 and (w / t) < gates_cfg.min_image_coverage
        ]
        checks.append(
            GateCheckResult(
                name="G5_IMAGE_COVERAGE",
                passed=(len(bad_img) == 0),
                detail="ok" if not bad_img else ", ".join(bad_img),
            )
        )

        # G6: Price sanity (0 invalid rows in SQLite + sanitized rate < max_sanitized_rate)
        bad_prices = cat_con.execute(
            """
            SELECT COUNT(*) FROM offers
            WHERE selling_price_cents <= 0
               OR (card_price_cents IS NOT NULL AND (card_price_cents <= 0 OR card_price_cents >= selling_price_cents))
               OR (promo_effective_unit_cents IS NOT NULL AND (promo_effective_unit_cents <= 0 OR promo_effective_unit_cents >= selling_price_cents))
               OR (promo_combo_total_cents IS NOT NULL AND promo_combo_total_cents <= 0)
               OR (promo_min_qty IS NOT NULL AND promo_min_qty < 2)
            """
        ).fetchone()[0]
        san = manifest.get("sanitization", {})
        san_card = int(san.get("sanitized_card_prices", 0))
        san_promo = int(san.get("sanitized_promos", 0))
        total_offers = sum(offers_by_r.values()) or 1
        san_rate = (san_card + san_promo) / total_offers
        rate_ok = (san_card + san_promo) < gates_cfg.min_sanitized_sample or san_rate <= gates_cfg.max_sanitized_rate
        checks.append(
            GateCheckResult(
                name="G6_PRICE_SANITY",
                passed=(bad_prices == 0 and rate_ok),
                detail=f"invalid_rows={bad_prices}, sanitized_card={san_card}, sanitized_promo={san_promo}, rate={san_rate:.4f}",
            )
        )

        # G7: Availability domain
        bad_avail = cat_con.execute(
            """
            SELECT COUNT(*) FROM offers
            WHERE availability_status IS NULL
               OR availability_status NOT IN ('in_stock', 'listed_unknown', 'out_of_stock')
            """
        ).fetchone()[0]
        checks.append(
            GateCheckResult(
                name="G7_AVAILABILITY_DOMAIN",
                passed=(bad_avail == 0),
                detail=f"invalid={bad_avail}",
            )
        )

        # G9: History RLE sanity
        rle_cnt = hist_con.execute("SELECT COUNT(*) FROM price_change_events").fetchone()[0]
        h_max_dt = manifest.get("history_max_dt")
        g9_ok = rle_cnt >= gates_cfg.min_history_rle_events and h_max_dt == manifest.get("data_dt")
        checks.append(
            GateCheckResult(
                name="G9_HISTORY_RLE_SANITY",
                passed=g9_ok,
                detail=f"events={rle_cnt}, history_max_dt={h_max_dt}",
            )
        )

        # G10: Cross-DB consistency
        cat_ti = cat_con.execute("SELECT COUNT(*) FROM trade_items").fetchone()[0]
        bask_ti = bask_con.execute("SELECT COUNT(*) FROM basket_items").fetchone()[0]
        cat_avail_offers = cat_con.execute(
            "SELECT COUNT(*) FROM offers WHERE availability_status <> 'out_of_stock'"
        ).fetchone()[0]
        bask_offers = bask_con.execute("SELECT COUNT(*) FROM basket_offers").fetchone()[0]
        g10_ok = (cat_ti == bask_ti) and (cat_avail_offers == bask_offers)
        checks.append(
            GateCheckResult(
                name="G10_CROSS_DB_CONSISTENCY",
                passed=g10_ok,
                detail=f"items={cat_ti}/{bask_ti}, offers={cat_avail_offers}/{bask_offers}",
            )
        )
    finally:
        cat_con.close()
        hist_con.close()
        bask_con.close()

    # G8: SQLite integrity & immutable RO open
    db_results = {name: _check_sqlite_immutable(tmp_dir / name) for name in ("catalog.sqlite", "history.sqlite", "basket.sqlite")}
    g8_ok = all(ok for ok, _ in db_results.values())
    checks.append(
        GateCheckResult(
            name="G8_SQLITE_INTEGRITY",
            passed=g8_ok,
            detail="; ".join(f"{k}:{msg}" for k, (_, msg) in db_results.items()),
        )
    )

    return checks
