"""Chronological splitting and evaluation metrics.

Why each metric:

MAE  - mean absolute error, in the target's own units. "On average we are off
       by this much." Easy to explain to a non-specialist, and it does not
       over-punish the occasional large miss.
RMSE - root mean squared error, same units, but squares the errors first, so
       large misses count disproportionately. RMSE >> MAE means the model is
       usually fine but occasionally badly wrong.
R2   - fraction of the variance the model explains vs just predicting the mean.
       1.0 is perfect, 0.0 is no better than the mean. WARNING: on panel data
       with very differently-sized buildings, most variance is *between*
       buildings and is trivially explainable, so R2 flatters the model. Always
       read it next to nMAE and the baseline comparison.
nMAE - MAE as a percentage of the mean actual value. Scale-free, so it can be
       compared across energy / traffic / AQI. Defined even when actuals are 0
       (unlike MAPE), which matters for vehicle counts.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Dict, Optional, Tuple

import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

from .config import TRAIN_FRACTION, VALIDATION_FRACTION


@dataclass
class Metrics:
    mae: float
    rmse: float
    r2: float
    n_mae_pct: float
    n: int

    def as_dict(self) -> Dict[str, float]:
        return asdict(self)


def compute_metrics(y_true, y_pred) -> Metrics:
    y_true = np.asarray(y_true, dtype=float)
    y_pred = np.asarray(y_pred, dtype=float)
    mae = float(mean_absolute_error(y_true, y_pred))
    rmse = float(np.sqrt(mean_squared_error(y_true, y_pred)))
    r2 = float(r2_score(y_true, y_pred)) if len(y_true) > 1 else float("nan")
    mean_actual = float(np.mean(np.abs(y_true)))
    n_mae = (mae / mean_actual * 100.0) if mean_actual > 0 else float("nan")
    return Metrics(
        mae=round(mae, 4),
        rmse=round(rmse, 4),
        r2=round(r2, 4),
        n_mae_pct=round(n_mae, 3),
        n=int(len(y_true)),
    )


def chronological_split(
    df: pd.DataFrame,
    ts_col: str = "timestamp",
    train_fraction: float = TRAIN_FRACTION,
    validation_fraction: float = VALIDATION_FRACTION,
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Split on the TIME axis, not randomly.

    Cut points are chosen on the global timeline and applied to every building,
    so train is strictly older than validation, which is strictly older than
    test. A random split would let the model train on Thursday and be tested on
    Wednesday, which is not a forecast — it is reading the answer.
    """
    if df.empty:
        return df, df, df

    times = np.sort(df[ts_col].unique())
    train_cut = times[int(len(times) * train_fraction)]
    val_cut = times[int(len(times) * (train_fraction + validation_fraction))]

    train = df[df[ts_col] < train_cut]
    validation = df[(df[ts_col] >= train_cut) & (df[ts_col] < val_cut)]
    test = df[df[ts_col] >= val_cut]
    return train, validation, test


def seasonal_naive_metrics(
    df: pd.DataFrame, target_col: str, season_lag_col: Optional[str]
) -> Optional[Metrics]:
    """Baseline: predict 'the same hour yesterday'.

    This is the honest bar for an hourly forecaster. Beating the mean (R2 > 0)
    is easy; beating seasonal naive means the model actually learned something
    beyond the daily cycle.
    """
    if season_lag_col is None or season_lag_col not in df.columns:
        return None
    subset = df[[target_col, season_lag_col]].dropna()
    if subset.empty:
        return None
    return compute_metrics(subset[target_col], subset[season_lag_col])


def persistence_metrics(
    df: pd.DataFrame, target_col: str, lag1_col: Optional[str]
) -> Optional[Metrics]:
    """Baseline: predict 'the same as the previous hour'."""
    if lag1_col is None or lag1_col not in df.columns:
        return None
    subset = df[[target_col, lag1_col]].dropna()
    if subset.empty:
        return None
    return compute_metrics(subset[target_col], subset[lag1_col])


def skill_score(model: Metrics, baseline: Optional[Metrics]) -> Optional[float]:
    """How much of the baseline's error the model removes.

    0.0 = no better than the baseline; 1.0 = perfect; negative = worse.
    """
    if baseline is None or baseline.mae == 0:
        return None
    return round(1.0 - (model.mae / baseline.mae), 4)
