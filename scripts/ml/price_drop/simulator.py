"""Pure-Python + Polars Trigger-or-Deadline economic simulator for Buy Now vs. Wait."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Any

import polars as pl


@dataclass(frozen=True)
class SimulationResult:
    """Summary of Trigger-or-Deadline economic simulation at a given threshold."""

    threshold: float
    c_wait: float
    stockout_penalty: float
    n_total: int
    n_wait: int
    wait_rate: float
    n_trigger_hits: int
    n_deadline_fallbacks: int
    n_price_increases_on_wait: int
    n_stockouts_on_wait: int
    gross_savings_pct: float
    net_savings_pct: float
    net_savings_on_wait_pct: float
    net_savings_soles: float
    oracle_savings_pct: float
    capture_ratio: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def simulate_policy(
    df: pl.DataFrame,
    probs: Sequence[float],
    threshold: float,
    stockout_penalty: float = 0.10,
    c_wait: float = 0.0,
) -> SimulationResult:
    """Simulate Trigger-or-Deadline policy over labeled rows."""
    n_total = df.height
    if n_total == 0:
        return SimulationResult(
            threshold=float(threshold),
            c_wait=float(c_wait),
            stockout_penalty=float(stockout_penalty),
            n_total=0,
            n_wait=0,
            wait_rate=0.0,
            n_trigger_hits=0,
            n_deadline_fallbacks=0,
            n_price_increases_on_wait=0,
            n_stockouts_on_wait=0,
            gross_savings_pct=0.0,
            net_savings_pct=0.0,
            net_savings_on_wait_pct=0.0,
            net_savings_soles=0.0,
            oracle_savings_pct=0.0,
            capture_ratio=0.0,
        )

    prices = df["target_price"].to_list()
    stockouts = df["is_stockout_7d"].to_list()
    trig_prices = df["first_trigger_p_fut"].to_list()
    last_prices = df["last_p_fut"].to_list()
    min_prices = df["min_p_fut"].to_list()

    n_wait = 0
    n_trigger_hits = 0
    n_deadline_fallbacks = 0
    n_price_increases = 0
    n_stockouts_wait = 0

    sum_gross_rel = 0.0
    sum_net_rel = 0.0
    sum_net_soles = 0.0
    sum_oracle_rel = 0.0

    for i in range(n_total):
        p_t = float(prices[i])
        is_so = bool(stockouts[i])
        min_p = min_prices[i]

        if not is_so and min_p is not None and p_t > 0:
            oracle_rel = max(0.0, (p_t - float(min_p)) / p_t - c_wait)
            sum_oracle_rel += oracle_rel

        if float(probs[i]) < threshold:
            continue

        n_wait += 1
        if is_so:
            n_stockouts_wait += 1
            rel_net = -(stockout_penalty + c_wait)
            sum_net_rel += rel_net
            sum_net_soles += rel_net * p_t
        else:
            tp = trig_prices[i]
            if tp is not None:
                n_trigger_hits += 1
                rel_gross = (p_t - float(tp)) / p_t
            else:
                n_deadline_fallbacks += 1
                lp = last_prices[i]
                rel_gross = (p_t - float(lp)) / p_t if lp is not None else 0.0
                if rel_gross < 0.0:
                    n_price_increases += 1
            rel_net = rel_gross - c_wait
            sum_gross_rel += rel_gross
            sum_net_rel += rel_net
            sum_net_soles += rel_net * p_t

    wait_rate = n_wait / n_total
    gross_savings_pct = sum_gross_rel / n_total
    net_savings_pct = sum_net_rel / n_total
    net_savings_on_wait_pct = (sum_net_rel / n_wait) if n_wait > 0 else 0.0
    oracle_savings_pct = sum_oracle_rel / n_total
    capture_ratio = (net_savings_pct / oracle_savings_pct) if oracle_savings_pct > 1e-12 else 0.0

    return SimulationResult(
        threshold=float(threshold),
        c_wait=float(c_wait),
        stockout_penalty=float(stockout_penalty),
        n_total=n_total,
        n_wait=n_wait,
        wait_rate=round(wait_rate, 6),
        n_trigger_hits=n_trigger_hits,
        n_deadline_fallbacks=n_deadline_fallbacks,
        n_price_increases_on_wait=n_price_increases,
        n_stockouts_on_wait=n_stockouts_wait,
        gross_savings_pct=round(gross_savings_pct, 6),
        net_savings_pct=round(net_savings_pct, 6),
        net_savings_on_wait_pct=round(net_savings_on_wait_pct, 6),
        net_savings_soles=round(sum_net_soles, 2),
        oracle_savings_pct=round(oracle_savings_pct, 6),
        capture_ratio=round(capture_ratio, 6),
    )


def optimize_threshold(
    df_cal: pl.DataFrame,
    probs_cal: Sequence[float],
    stockout_penalty: float = 0.10,
    c_wait: float = 0.0,
    min_wait_rate: float = 0.005,
) -> tuple[float, SimulationResult]:
    """Select probability threshold on calibration set maximizing net_savings_pct."""
    if df_cal.height == 0:
        empty = simulate_policy(df_cal, probs_cal, 0.5, stockout_penalty, c_wait)
        return 0.5, empty

    candidates = [round(0.05 + 0.05 * k, 2) for k in range(19)]  # 0.05 .. 0.95
    best_th = 0.50
    best_res = simulate_policy(df_cal, probs_cal, best_th, stockout_penalty, c_wait)

    for th in candidates:
        res = simulate_policy(df_cal, probs_cal, th, stockout_penalty, c_wait)
        if res.wait_rate < min_wait_rate:
            continue
        if res.net_savings_pct > best_res.net_savings_pct or (
            best_res.wait_rate < min_wait_rate and res.wait_rate >= min_wait_rate
        ):
            best_th = th
            best_res = res

    return best_th, best_res


def simulate_sensitivity_grid(
    df: pl.DataFrame,
    probs: Sequence[float],
    threshold: float,
    stockout_penalty: float = 0.10,
    c_wait_grid: Sequence[float] = (0.0, 0.005, 0.01),
) -> list[dict[str, Any]]:
    """Evaluate fixed threshold across c_wait sensitivity grid."""
    out: list[dict[str, Any]] = []
    for cw in c_wait_grid:
        res = simulate_policy(df, probs, threshold=threshold, stockout_penalty=stockout_penalty, c_wait=float(cw))
        out.append(
            {
                "c_wait": float(cw),
                "wait_rate": res.wait_rate,
                "net_savings_pct": res.net_savings_pct,
                "net_savings_soles": res.net_savings_soles,
                "capture_ratio": res.capture_ratio,
            }
        )
    return out
