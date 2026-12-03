"""Pure-Python + Polars causal heuristic baseline for 7-day price-drop prediction."""

from __future__ import annotations

import math
from typing import Any

import polars as pl


class HeuristicBaseline:
    """Transparent causal rule-based baseline using competitive pressure, calendar, and price dynamics."""

    def __init__(self, base_rate: float = 0.05) -> None:
        self.base_rate = float(base_rate)

    def fit(self, df_train: pl.DataFrame) -> HeuristicBaseline:
        if df_train.height > 0 and "y_drop" in df_train.columns:
            mean_val = df_train["y_drop"].mean()
            rate = float(mean_val) if isinstance(mean_val, (int, float)) else 0.05
            self.base_rate = min(max(rate, 0.01), 0.50)
        return self

    def predict_proba(self, df: pl.DataFrame) -> list[float]:
        if df.height == 0:
            return []
        base_logit = math.log(self.base_rate / (1.0 - self.base_rate))
        mp_gap = df["mp_brecha_vs_min_pct"].to_list() if "mp_brecha_vs_min_pct" in df.columns else [0.0] * df.height
        comp_drop = df["competitor_dropped_3d_flag"].to_list() if "competitor_dropped_3d_flag" in df.columns else [0.0] * df.height
        pre_camp = df["in_pre_campaign_7d_flag"].to_list() if "in_pre_campaign_7d_flag" in df.columns else [0.0] * df.height
        hike = df["recent_hike_flag"].to_list() if "recent_hike_flag" in df.columns else [0.0] * df.height
        fake = df["es_descuento_ficticio"].to_list() if "es_descuento_ficticio" in df.columns else [0.0] * df.height

        probs: list[float] = []
        for i in range(df.height):
            score = (
                base_logit
                + 1.5 * min(max(float(mp_gap[i]), 0.0), 0.5)
                + 0.8 * float(comp_drop[i])
                + 0.6 * float(pre_camp[i])
                + 0.5 * float(hike[i])
                - 0.4 * float(fake[i])
            )
            p = 1.0 / (1.0 + math.exp(-max(min(score, 20.0), -20.0)))
            probs.append(p)
        return probs

    def to_dict(self) -> dict[str, Any]:
        return {"base_rate": self.base_rate}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> HeuristicBaseline:
        return cls(base_rate=float(data.get("base_rate", 0.05)))
