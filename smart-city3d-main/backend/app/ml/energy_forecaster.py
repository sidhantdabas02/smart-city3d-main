"""Energy consumption forecaster (kW, one hour ahead)."""
from __future__ import annotations

import pandas as pd
from sqlalchemy.orm import Session

from .base_forecaster import TimeSeriesForecaster
from .config import ENERGY_MODEL_NAME
from .data_access import load_energy_frame, load_recent_energy


class EnergyForecaster(TimeSeriesForecaster):
    model_name = ENERGY_MODEL_NAME
    target_col = "energy_consumption"
    unit = "kW"
    # voltage / power_factor are essentially measurement noise around fixed
    # nominal values in this dataset, so lagging them adds columns without
    # adding signal. Deliberately excluded.
    extra_lag_cols = ()

    def load_training_frame(self, session: Session) -> pd.DataFrame:
        return load_energy_frame(session)

    def load_inference_frame(self, session: Session, building_id: int, before) -> pd.DataFrame:
        return load_recent_energy(session, building_id, before)

    def postprocess(self, value: float) -> float:
        # Consumption cannot be negative.
        return round(max(float(value), 0.0), 3)
