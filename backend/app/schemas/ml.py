"""Request/response schemas for the ML inference API.

`protected_namespaces=()` is set where fields begin with `model_`: Pydantic v2
reserves that prefix by default, and these names (model_name, model_version)
are the domain's own vocabulary and match the predictions.model_version column.
"""
from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class ForecastRequest(BaseModel):
    building_id: int = Field(..., ge=1, description="Building to forecast for.")
    horizon_hours: int = Field(
        1, ge=1, le=24,
        description="How many hours ahead. Beyond 1 the model feeds its own output back in, so error compounds.",
    )
    origin: Optional[datetime] = Field(
        None,
        description="Forecast from just after this instant. Defaults to the latest reading in the database.",
    )
    persist: bool = Field(
        False,
        description="Also write the results to the predictions table, tagged with model_version.",
    )


class ForecastPoint(BaseModel):
    target_timestamp: datetime
    predicted_value: float
    # Traffic only: band derived from the predicted count.
    congestion_level: Optional[str] = None


class ForecastResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    building_id: int
    model_name: str
    model_version: str
    target: str
    unit: str
    origin: datetime
    horizon_hours: int
    persisted: bool
    persisted_ids: List[int] = Field(default_factory=list)
    points: List[ForecastPoint]
    note: str = Field(
        default=(
            "Point forecast from a model trained on synthetic seed data. "
            "confidence_score is intentionally not populated: the estimator "
            "produces point predictions with no calibrated uncertainty, and "
            "inventing a number would be misleading."
        )
    )


class AnomalyPoint(BaseModel):
    building_id: int
    building_name: str
    building_type: str
    timestamp: datetime
    observed_value: float
    expected_value: float
    z_score: float
    direction: str


class AnomalyResponse(BaseModel):
    start_time: datetime
    end_time: datetime
    building_id: Optional[int] = None
    readings_evaluated: int
    anomaly_count: int
    anomaly_rate_pct: float
    z_threshold: float
    window_days: int
    anomalies: List[AnomalyPoint]


class ModelInfo(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    model_name: str
    model_version: str
    version_tag: str
    target: str
    unit: str
    selected_estimator: str
    trained_at: Optional[str] = None
    rows_train: int
    rows_test: int
    n_features: int
    test_metrics: Optional[Dict[str, Any]] = None
    skill_vs_seasonal_naive: Optional[float] = None
    data_note: Optional[str] = None
