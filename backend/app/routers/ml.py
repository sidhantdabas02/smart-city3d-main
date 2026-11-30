"""ML inference endpoints.

Training is deliberately NOT exposed here. It is slow, it reads the whole
history, and it overwrites the artifacts every live request depends on, so it
stays a development/operations task (scripts/train_models.py).

POST is used for the forecast endpoints because they can create rows
(`persist=true`); the read-only anomaly and model-listing endpoints use GET.
"""
from datetime import datetime, timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.ml import (
    AnomalyResponse,
    ForecastRequest,
    ForecastResponse,
    ModelInfo,
)
from app.services.ml_prediction_service import MLPredictionService

router = APIRouter(prefix="/ml", tags=["Machine Learning"])

DEFAULT_ANOMALY_WINDOW_DAYS = 30


@router.get(
    "/models",
    response_model=List[ModelInfo],
    summary="List trained models",
    description="Metadata and held-out test metrics for each trained model artifact.",
)
def list_models(db: Session = Depends(get_db)):
    return MLPredictionService(db).list_models()


@router.post(
    "/energy/forecast",
    response_model=ForecastResponse,
    status_code=status.HTTP_200_OK,
    summary="Forecast energy consumption",
    description="Predict energy consumption (kW) for the hours following the origin.",
)
def forecast_energy(payload: ForecastRequest, db: Session = Depends(get_db)):
    return MLPredictionService(db).forecast_energy(
        payload.building_id, payload.horizon_hours, payload.origin, payload.persist
    )


@router.post(
    "/traffic/predict",
    response_model=ForecastResponse,
    summary="Predict traffic volume",
    description="Predict vehicle count per hour, with the congestion band derived from it.",
)
def predict_traffic(payload: ForecastRequest, db: Session = Depends(get_db)):
    return MLPredictionService(db).predict_traffic(
        payload.building_id, payload.horizon_hours, payload.origin, payload.persist
    )


@router.post(
    "/air-quality/predict",
    response_model=ForecastResponse,
    summary="Predict AQI",
    description="Predict the air quality index using lagged pollutant and traffic features.",
)
def predict_air_quality(payload: ForecastRequest, db: Session = Depends(get_db)):
    return MLPredictionService(db).predict_air_quality(
        payload.building_id, payload.horizon_hours, payload.origin, payload.persist
    )


@router.get(
    "/anomalies/energy",
    response_model=AnomalyResponse,
    summary="Detect energy anomalies",
    description=(
        "Readings that are unusual for that building at that hour of day, "
        "scored with a seasonal rolling z-score."
    ),
)
def energy_anomalies(
    start_time: Optional[datetime] = Query(None, description="Defaults to 30 days before end_time."),
    end_time: Optional[datetime] = Query(None, description="Defaults to now."),
    building_id: Optional[int] = Query(None, ge=1),
    z_threshold: float = Query(3.0, ge=1.0, le=10.0, description="Standard deviations before flagging."),
    limit: int = Query(100, ge=1, le=1000),
    db: Session = Depends(get_db),
):
    end = end_time or datetime.utcnow()
    start = start_time or (end - timedelta(days=DEFAULT_ANOMALY_WINDOW_DAYS))
    return MLPredictionService(db).detect_energy_anomalies(
        start, end, building_id, z_threshold, limit
    )
