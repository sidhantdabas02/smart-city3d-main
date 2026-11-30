"""Traffic volume predictor (vehicles/hour, one hour ahead).

Target choice: `vehicle_count` rather than `congestion_level`. A continuous
target is the more useful ML problem -- it carries magnitude information that a
three-way category throws away, and the category can be recovered afterwards.
Congestion bands are derived from the predicted count using per-building
boundaries learned from TRAINING data only.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

import pandas as pd
from sqlalchemy.orm import Session

from .base_forecaster import TimeSeriesForecaster
from .config import TRAFFIC_MODEL_NAME
from .data_access import load_recent_traffic, load_traffic_frame
from .registry import load_artifact

LOW, MEDIUM, HIGH = "low", "medium", "high"


class TrafficPredictor(TimeSeriesForecaster):
    model_name = TRAFFIC_MODEL_NAME
    target_col = "vehicle_count"
    unit = "vehicles/hour"
    # Speed is a genuine leading indicator of volume, but only its PAST values
    # may be used -- the speed at time T is not known when predicting T.
    extra_lag_cols = ("average_speed",)

    def load_training_frame(self, session: Session) -> pd.DataFrame:
        return load_traffic_frame(session)

    def load_inference_frame(self, session: Session, building_id: int, before) -> pd.DataFrame:
        return load_recent_traffic(session, building_id, before)

    def postprocess(self, value: float) -> float:
        # Vehicle counts are non-negative whole numbers.
        return float(max(int(round(value)), 0))

    def fit_extras(self, train_df: pd.DataFrame) -> Dict[str, Any]:
        """Learn per-building count boundaries between congestion bands.

        Uses training rows only, so the thresholds carry no test-set
        information. The boundary sits midway between the highest count still
        labelled `low` and the lowest count labelled `medium` (and likewise for
        medium/high), which is robust to the overlap that noise creates.
        """
        thresholds: Dict[int, Dict[str, float]] = {}
        if "congestion_level" not in train_df.columns:
            return {"congestion_thresholds": thresholds}

        for building_id, group in train_df.groupby("building_id", observed=True):
            counts = {
                level: group.loc[group["congestion_level"] == level, "vehicle_count"]
                for level in (LOW, MEDIUM, HIGH)
            }

            def boundary(lower: str, upper: str) -> Optional[float]:
                lo, hi = counts.get(lower), counts.get(upper)
                if lo is None or hi is None or lo.empty or hi.empty:
                    return None
                return float((lo.max() + hi.min()) / 2.0)

            low_medium = boundary(LOW, MEDIUM)
            medium_high = boundary(MEDIUM, HIGH)
            if low_medium is not None and medium_high is not None:
                thresholds[int(building_id)] = {
                    "low_medium": round(low_medium, 2),
                    "medium_high": round(medium_high, 2),
                }
        return {"congestion_thresholds": thresholds}

    def derive_congestion(self, building_id: int, vehicle_count: float) -> Optional[str]:
        """Map a predicted count back to a congestion band."""
        extras = load_artifact(self.model_name).extras or {}
        thresholds = (extras.get("congestion_thresholds") or {}).get(int(building_id))
        if not thresholds:
            return None
        if vehicle_count < thresholds["low_medium"]:
            return LOW
        if vehicle_count < thresholds["medium_high"]:
            return MEDIUM
        return HIGH
