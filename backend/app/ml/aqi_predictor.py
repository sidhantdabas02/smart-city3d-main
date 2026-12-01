"""AQI forecaster (index value, one hour ahead).

IMPORTANT LEAKAGE DECISION
--------------------------
PM2.5, PM10 and CO2 are available on the same row as AQI, and using them would
produce a spectacular R2 -- but it would be meaningless here. In the Phase 7
generator, pm2_5 is computed *from* aqi (pm2_5 = aqi * 0.45 + noise) and pm10
is computed from pm2_5. A contemporaneous PM feature is therefore a
near-deterministic function of the target: the model would be reading the
answer, not forecasting it.

Real-world instruments have the same problem for a different reason: AQI is by
definition derived from pollutant concentrations, so same-timestamp pollutants
are target-derived features in any dataset, synthetic or not.

So every pollutant feature here is LAGGED (>= 1 hour). Same-hour values are
never used.
"""
from __future__ import annotations

import pandas as pd
from sqlalchemy.orm import Session

from .base_forecaster import TimeSeriesForecaster
from .config import AQI_MODEL_NAME
from .data_access import load_aqi_frame, load_recent_aqi


class AqiPredictor(TimeSeriesForecaster):
    model_name = AQI_MODEL_NAME
    target_col = "aqi"
    unit = "AQI"
    # All lagged only -- see the module docstring. vehicle_count is included
    # because traffic is a genuine leading indicator of air quality (and the
    # Phase 8 analytics measured r = 0.70 between them in this dataset).
    extra_lag_cols = ("pm2_5", "pm10", "co2_level", "vehicle_count")

    def load_training_frame(self, session: Session) -> pd.DataFrame:
        return load_aqi_frame(session)

    def load_inference_frame(self, session: Session, building_id: int, before) -> pd.DataFrame:
        return load_recent_aqi(session, building_id, before)

    def postprocess(self, value: float) -> float:
        # AQI is a bounded integer index.
        return float(min(max(int(round(value)), 0), 500))
