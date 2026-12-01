"""Reusable feature engineering, shared by all three forecasters.

LEAKAGE RULE enforced here, once, for every model:

    for a prediction at time T,  every feature must be derived from data <= T-1,
    except calendar features of T itself (hour, weekday, ...), which are known
    in advance and therefore legitimate.

Concretely: lag features use shift(k) with k >= 1, and rolling features are
computed on an already-shifted series, so the current row's own value can
never enter its own feature vector. All grouping is per building, so one
building's history never leaks into another's.
"""
from __future__ import annotations

from typing import Iterable, List, Sequence

import numpy as np
import pandas as pd

from .config import BUILDING_TYPES

GROUP_COL = "building_id"
TS_COL = "timestamp"


def create_time_features(df: pd.DataFrame, ts_col: str = TS_COL) -> pd.DataFrame:
    """Calendar features of the target timestamp.

    These are safe: at prediction time we always know what hour and weekday we
    are predicting for. They are not derived from the target value.
    """
    df = df.copy()
    ts = df[ts_col]
    df["hour"] = ts.dt.hour
    df["day_of_week"] = ts.dt.dayofweek
    df["is_weekend"] = (ts.dt.dayofweek >= 5).astype(int)
    df["day_of_year"] = ts.dt.dayofyear
    # Cyclical encoding so 23:00 and 00:00 are adjacent rather than far apart.
    df["hour_sin"] = np.sin(2 * np.pi * df["hour"] / 24.0)
    df["hour_cos"] = np.cos(2 * np.pi * df["hour"] / 24.0)
    return df


def create_lag_features(
    df: pd.DataFrame,
    value_col: str,
    lags: Sequence[int],
    group_col: str = GROUP_COL,
    ts_col: str = TS_COL,
) -> pd.DataFrame:
    """Past values of `value_col`. shift(k) with k >= 1 guarantees no leakage."""
    df = df.sort_values([group_col, ts_col]).copy()
    grouped = df.groupby(group_col, observed=True)[value_col]
    for lag in lags:
        if lag < 1:
            raise ValueError(f"lag must be >= 1 to avoid leakage, got {lag}")
        df[f"{value_col}_lag_{lag}"] = grouped.shift(lag)
    return df


def create_rolling_features(
    df: pd.DataFrame,
    value_col: str,
    windows: Sequence[int],
    group_col: str = GROUP_COL,
    ts_col: str = TS_COL,
) -> pd.DataFrame:
    """Rolling mean/std over PAST values only.

    The series is shifted by one before rolling, so the window for row T covers
    [T-window, T-1] and never includes y[T] itself.
    """
    df = df.sort_values([group_col, ts_col]).copy()
    shifted_name = f"__shifted_{value_col}"
    df[shifted_name] = df.groupby(group_col, observed=True)[value_col].shift(1)

    for window in windows:
        if window < 2:
            raise ValueError(f"rolling window must be >= 2, got {window}")
        grouped = df.groupby(group_col, observed=True)[shifted_name]
        df[f"{value_col}_rollmean_{window}"] = grouped.transform(
            lambda s, w=window: s.rolling(w, min_periods=1).mean()
        )
        df[f"{value_col}_rollstd_{window}"] = grouped.transform(
            lambda s, w=window: s.rolling(w, min_periods=2).std()
        )

    return df.drop(columns=[shifted_name])


def create_building_features(df: pd.DataFrame) -> pd.DataFrame:
    """Static building attributes.

    building_type is one-hot encoded against the fixed BUILDING_TYPES list so
    the feature matrix has the same columns during training and inference even
    if a request involves a type that happened not to appear in a batch.
    Using type/area/floors rather than building_id lets the model generalise
    to a building it has never seen.
    """
    df = df.copy()
    for building_type in BUILDING_TYPES:
        df[f"type_{building_type}"] = (df["building_type"] == building_type).astype(int)
    return df


def building_feature_columns() -> List[str]:
    return ["area", "floors"] + [f"type_{t}" for t in BUILDING_TYPES]


def time_feature_columns() -> List[str]:
    return ["hour", "day_of_week", "is_weekend", "day_of_year", "hour_sin", "hour_cos"]


def lag_feature_columns(value_col: str, lags: Iterable[int]) -> List[str]:
    return [f"{value_col}_lag_{lag}" for lag in lags]


def rolling_feature_columns(value_col: str, windows: Iterable[int]) -> List[str]:
    cols: List[str] = []
    for window in windows:
        cols.append(f"{value_col}_rollmean_{window}")
        cols.append(f"{value_col}_rollstd_{window}")
    return cols
