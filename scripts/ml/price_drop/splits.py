"""Temporal state machine (INSUFFICIENT_DATA -> BOOTSTRAP -> WALK_FORWARD_READY) with H=7d embargo."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from scripts.ml.price_drop.config import PriceDropConfig, Regime


@dataclass(frozen=True)
class FoldSpec:
    """Single expanding walk-forward validation fold with strict H-day embargo."""

    fold_id: int
    train_dates: tuple[date, ...]
    embargo_dates: tuple[date, ...]
    val_dates: tuple[date, ...]


@dataclass(frozen=True)
class SplitPlan:
    """Complete temporal split plan for training, calibration, embargo, and holdout."""

    regime: Regime
    status_banner: str
    n_available_days: int
    max_dt: date | None
    right_censor_cutoff: date | None
    folds: tuple[FoldSpec, ...]
    train_dates: tuple[date, ...]
    inner_train_dates: tuple[date, ...]
    inner_cal_dates: tuple[date, ...]
    embargo_dates: tuple[date, ...]
    test_dates: tuple[date, ...]
    reason: str = ""


def assert_no_embargo_violation(
    train_dates: Sequence[date],
    eval_dates: Sequence[date],
    horizon_days: int,
) -> None:
    """Raise ValueError if any training date is within `horizon_days` of `min(eval_dates)`."""
    if not train_dates or not eval_dates:
        return
    cutoff = min(eval_dates) - timedelta(days=horizon_days)
    bad = [d for d in train_dates if d > cutoff]
    if bad:
        raise ValueError(
            f"Temporal embargo violation: train dates {bad} exceed cutoff {cutoff} (H={horizon_days}d)"
        )


def _build_walk_forward_folds(
    labelable: list[date],
    cfg: PriceDropConfig,
) -> tuple[tuple[FoldSpec, ...], tuple[date, ...], tuple[date, ...], tuple[date, ...]] | None:
    """Try building >= min_wf_folds non-overlapping CV folds + untouched final holdout."""
    h_delta = timedelta(days=cfg.horizon_days)
    for hw in range(cfg.val_window_days, 0, -1):
        if len(labelable) <= hw:
            continue
        test_dates = tuple(labelable[-hw:])
        test_start = test_dates[0]
        pre_holdout = [d for d in labelable if d <= test_start - h_delta]
        if len(pre_holdout) < cfg.min_wf_folds + 3:
            continue

        for vw in range(cfg.val_window_days, 0, -1):
            for min_train_len in (5, 3):
                folds_rev: list[FoldSpec] = []
                cursor = len(pre_holdout)
                while cursor >= vw + min_train_len:
                    val_slice = tuple(pre_holdout[cursor - vw : cursor])
                    val_start = val_slice[0]
                    tr = tuple(d for d in pre_holdout if d <= val_start - h_delta)
                    if len(tr) < min_train_len:
                        break
                    emb = tuple(d for d in pre_holdout if val_start - h_delta < d < val_start)
                    assert_no_embargo_violation(tr, val_slice, cfg.horizon_days)
                    folds_rev.append(
                        FoldSpec(
                            fold_id=0,
                            train_dates=tr,
                            embargo_dates=emb,
                            val_dates=val_slice,
                        )
                    )
                    cursor -= vw

                if len(folds_rev) >= cfg.min_wf_folds:
                    folds_chrono = tuple(
                        FoldSpec(
                            fold_id=idx,
                            train_dates=f.train_dates,
                            embargo_dates=f.embargo_dates,
                            val_dates=f.val_dates,
                        )
                        for idx, f in enumerate(reversed(folds_rev))
                    )
                    train_dates = tuple(pre_holdout)
                    embargo_dates = tuple(d for d in labelable if test_start - h_delta < d < test_start)
                    assert_no_embargo_violation(train_dates, test_dates, cfg.horizon_days)
                    return folds_chrono, train_dates, embargo_dates, test_dates
    return None


def plan_temporal_splits(available_dates: Sequence[date], cfg: PriceDropConfig) -> SplitPlan:
    """Determine temporal regime and construct embargoed train/cal/holdout splits."""
    dates = sorted(set(available_dates))
    n_days = len(dates)
    if n_days == 0:
        return SplitPlan(
            regime=Regime.INSUFFICIENT_DATA,
            status_banner="INSUFFICIENT_DATA",
            n_available_days=0,
            max_dt=None,
            right_censor_cutoff=None,
            folds=(),
            train_dates=(),
            inner_train_dates=(),
            inner_cal_dates=(),
            embargo_dates=(),
            test_dates=(),
            reason="No capture dates found in DuckDB.",
        )

    max_dt = dates[-1]
    h_delta = timedelta(days=cfg.horizon_days)
    right_censor_cutoff = max_dt - h_delta
    labelable = [d for d in dates if d <= right_censor_cutoff]

    if n_days < cfg.min_bootstrap_days or len(labelable) < 2:
        return SplitPlan(
            regime=Regime.INSUFFICIENT_DATA,
            status_banner="INSUFFICIENT_DATA",
            n_available_days=n_days,
            max_dt=max_dt,
            right_censor_cutoff=right_censor_cutoff,
            folds=(),
            train_dates=(),
            inner_train_dates=(),
            inner_cal_dates=(),
            embargo_dates=(),
            test_dates=(),
            reason=f"Only {n_days} capture days available (minimum {cfg.min_bootstrap_days} required).",
        )

    if n_days >= cfg.min_wf_days:
        wf = _build_walk_forward_folds(labelable, cfg)
        if wf is not None:
            folds, train_dates, embargo_dates, test_dates = wf
            inner_train = train_dates[:-1]
            inner_cal = (train_dates[-1],)
            return SplitPlan(
                regime=Regime.WALK_FORWARD_READY,
                status_banner="WALK_FORWARD_READY",
                n_available_days=n_days,
                max_dt=max_dt,
                right_censor_cutoff=right_censor_cutoff,
                folds=folds,
                train_dates=train_dates,
                inner_train_dates=inner_train,
                inner_cal_dates=inner_cal,
                embargo_dates=embargo_dates,
                test_dates=test_dates,
                reason="",
            )

    # BOOTSTRAP regime
    max_holdout = 1 if len(labelable) <= 10 else min(cfg.val_window_days, max(1, len(labelable) // 4))
    chosen: tuple[tuple[date, ...], tuple[date, ...], tuple[date, ...]] | None = None
    for hw in range(max_holdout, 0, -1):
        test_d = tuple(labelable[-hw:])
        test_start = test_d[0]
        train_d = tuple(d for d in labelable if d <= test_start - h_delta)
        if train_d:
            emb_d = tuple(d for d in labelable if test_start - h_delta < d < test_start)
            assert_no_embargo_violation(train_d, test_d, cfg.horizon_days)
            chosen = (train_d, emb_d, test_d)
            break

    if chosen is None:
        return SplitPlan(
            regime=Regime.INSUFFICIENT_DATA,
            status_banner="INSUFFICIENT_DATA",
            n_available_days=n_days,
            max_dt=max_dt,
            right_censor_cutoff=right_censor_cutoff,
            folds=(),
            train_dates=(),
            inner_train_dates=(),
            inner_cal_dates=(),
            embargo_dates=(),
            test_dates=(),
            reason="No valid train/test split remains after H-day embargo.",
        )

    train_dates, embargo_dates, test_dates = chosen
    inner_train = train_dates[:-1] if len(train_dates) >= 2 else train_dates
    inner_cal_boot: tuple[date, ...] = (train_dates[-1],) if len(train_dates) >= 2 else train_dates
    return SplitPlan(
        regime=Regime.BOOTSTRAP,
        status_banner="PROVISIONAL_SHORT_HISTORY",
        n_available_days=n_days,
        max_dt=max_dt,
        right_censor_cutoff=right_censor_cutoff,
        folds=(),
        train_dates=train_dates,
        inner_train_dates=inner_train,
        inner_cal_dates=inner_cal_boot,
        embargo_dates=embargo_dates,
        test_dates=test_dates,
        reason="",
    )
