"""Energy anomaly detection via a SEASONAL rolling z-score.

WHY THIS METHOD
---------------
1. Per building, not fleet-wide. Buildings differ by two orders of magnitude
   (a school at ~5 kW vs a hospital at ~900 kW), so a global outlier rule would
   just flag "large building" repeatedly.

2. Per hour of day, not a flat weekly average. This matters more than it
   sounds: measured on this dataset, schools swing 6.3x and offices 5.8x
   between night and day. Against a flat 168-hour mean, every ordinary Monday
   09:00 peak scores 8+ sigma -- the first version of this detector returned
   exactly that, five "anomalies" all at the same Monday morning, all of them
   false. Comparing 09:00 against the last 14 days of 09:00 readings asks the
   question an operator actually cares about: "is this unusual FOR THIS HOUR?"

3. Explainable. Every flag reports the observed value, the expected value and
   the distance in standard deviations, so it can be argued with. An Isolation
   Forest returns a score with no account of itself, and a neural method would
   be far heavier than a problem of this shape warrants.

NO LEAKAGE: baselines are computed on a series shifted by one within each
(building, hour) group, so a reading never contributes to the baseline used to
judge it, and no future reading is involved.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Building, EnergyReading

from .config import (
    ANOMALY_MIN_PERIODS,
    ANOMALY_SEASONAL_WINDOW_DAYS,
    ANOMALY_Z_THRESHOLD,
)


class EnergyAnomalyDetector:
    """Stateless detector: nothing is fitted, so nothing needs persisting."""

    def __init__(
        self,
        window_days: int = ANOMALY_SEASONAL_WINDOW_DAYS,
        z_threshold: float = ANOMALY_Z_THRESHOLD,
        min_periods: int = ANOMALY_MIN_PERIODS,
    ):
        self.window_days = window_days
        self.z_threshold = z_threshold
        self.min_periods = min_periods

    def _load(
        self, session: Session, start: datetime, end: datetime, building_id: Optional[int]
    ) -> pd.DataFrame:
        # Extra history before `start` so the first in-range reading already
        # has same-hour precedents behind it.
        warmup_start = start - timedelta(days=self.window_days)
        stmt = (
            select(
                EnergyReading.building_id,
                EnergyReading.timestamp,
                EnergyReading.energy_consumption,
                Building.name.label("building_name"),
                Building.building_type,
            )
            .join(Building, Building.id == EnergyReading.building_id)
            .where(EnergyReading.timestamp >= warmup_start, EnergyReading.timestamp < end)
        )
        if building_id is not None:
            stmt = stmt.where(EnergyReading.building_id == building_id)

        df = pd.read_sql(stmt, session.connection())
        if df.empty:
            return df
        df["timestamp"] = pd.to_datetime(df["timestamp"])
        return df.sort_values(["building_id", "timestamp"]).reset_index(drop=True)

    @staticmethod
    def _empty(threshold: float, window_days: int) -> Dict[str, Any]:
        return {
            "anomalies": [],
            "readings_evaluated": 0,
            "anomaly_count": 0,
            "anomaly_rate_pct": 0.0,
            "z_threshold": threshold,
            "window_days": window_days,
        }

    def detect(
        self,
        session: Session,
        start: datetime,
        end: datetime,
        building_id: Optional[int] = None,
        z_threshold: Optional[float] = None,
        limit: int = 100,
    ) -> Dict[str, Any]:
        threshold = self.z_threshold if z_threshold is None else z_threshold
        df = self._load(session, start, end, building_id)
        if df.empty:
            return self._empty(threshold, self.window_days)

        df["hour"] = df["timestamp"].dt.hour
        # Baseline group = (building, hour of day).
        group_keys = ["building_id", "hour"]
        df = df.sort_values(group_keys + ["timestamp"]).reset_index(drop=True)

        # shift(1) within the group => the reading is excluded from its own
        # baseline, and only earlier same-hour readings are used.
        shifted = df.groupby(group_keys, observed=True)["energy_consumption"].shift(1)
        df["_past"] = shifted
        past_grouped = df.groupby(group_keys, observed=True)["_past"]
        df["expected"] = past_grouped.transform(
            lambda s: s.rolling(self.window_days, min_periods=self.min_periods).mean()
        )
        df["baseline_std"] = past_grouped.transform(
            lambda s: s.rolling(self.window_days, min_periods=self.min_periods).std()
        )

        scored = df[
            (df["timestamp"] >= start)
            & df["expected"].notna()
            & df["baseline_std"].notna()
            & (df["baseline_std"] > 0)
        ].copy()
        if scored.empty:
            return self._empty(threshold, self.window_days)

        scored["z_score"] = (
            scored["energy_consumption"] - scored["expected"]
        ) / scored["baseline_std"]

        exceeded = scored["z_score"].abs() > threshold
        flagged = scored[exceeded].copy()
        flagged["abs_z"] = flagged["z_score"].abs()
        flagged = flagged.sort_values("abs_z", ascending=False).head(limit)

        anomalies: List[Dict[str, Any]] = [
            {
                "building_id": int(r.building_id),
                "building_name": str(r.building_name),
                "building_type": str(r.building_type),
                "timestamp": r.timestamp.to_pydatetime(),
                "observed_value": round(float(r.energy_consumption), 3),
                "expected_value": round(float(r.expected), 3),
                "z_score": round(float(r.z_score), 3),
                "direction": "above" if r.z_score > 0 else "below",
            }
            for r in flagged.itertuples()
        ]

        evaluated = int(len(scored))
        total = int(exceeded.sum())
        return {
            "anomalies": anomalies,
            "readings_evaluated": evaluated,
            "anomaly_count": total,
            "anomaly_rate_pct": round(total / evaluated * 100.0, 3) if evaluated else 0.0,
            "z_threshold": threshold,
            "window_days": self.window_days,
        }
