"""ML inference service.

Distinct from PredictionService, which is CRUD over rows in the predictions
table. This one loads a fitted model, builds features for a specific case, runs
inference, and optionally records the result. It never trains: training is an
offline task run from scripts/train_models.py.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ml.anomaly_detector import EnergyAnomalyDetector
from app.ml.aqi_predictor import AqiPredictor
from app.ml.base_forecaster import TimeSeriesForecaster
from app.ml.config import version_tag
from app.ml.data_access import latest_timestamp
from app.ml.energy_forecaster import EnergyForecaster
from app.ml.registry import load_artifact
from app.ml.traffic_predictor import TrafficPredictor
from app.models import Building, Prediction

# prediction_type values written to the predictions table. These match the
# vocabulary the seeder already used, so analytics grouping stays consistent;
# model_version is what separates ML rows from seeded ones.
PREDICTION_TYPES = {
    "energy": "energy_consumption",
    "traffic": "traffic_volume",
    "aqi": "aqi",
}


class MLPredictionService:
    def __init__(self, db: Session):
        self.db = db

    # ---- helpers -----------------------------------------------------------
    def _ensure_building(self, building_id: int) -> None:
        if self.db.scalar(select(Building.id).where(Building.id == building_id)) is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Building with id={building_id} not found",
            )

    def _resolve_origin(self, building_id: int, origin: Optional[datetime]) -> datetime:
        if origin is not None:
            return origin.replace(tzinfo=None) if origin.tzinfo else origin
        latest = latest_timestamp(self.db, building_id)
        if latest is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Building {building_id} has no readings to forecast from.",
            )
        return latest

    def _run(
        self,
        forecaster: TimeSeriesForecaster,
        building_id: int,
        horizon_hours: int,
        origin: Optional[datetime],
    ) -> Tuple[List[Dict[str, Any]], datetime, Dict[str, Any]]:
        self._ensure_building(building_id)
        resolved_origin = self._resolve_origin(building_id, origin)
        try:
            artifact = load_artifact(forecaster.model_name)
        except FileNotFoundError as exc:
            # The model has not been trained yet: an operational problem, not a
            # bad request, so 503 rather than 4xx.
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    f"Model '{forecaster.model_name}' is not trained yet. "
                    f"Run: python -m scripts.train_models --model all"
                ),
            ) from exc
        try:
            points = forecaster.forecast(self.db, building_id, resolved_origin, horizon_hours)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return points, resolved_origin, artifact.metadata

    def _persist(
        self,
        building_id: int,
        prediction_type: str,
        model_version: str,
        points: List[Dict[str, Any]],
    ) -> List[int]:
        """Write model output to the predictions table.

        confidence_score is left NULL on purpose: the estimator emits point
        predictions with no calibrated uncertainty, and a fabricated number
        would be worse than an honest absence.
        """
        rows = [
            Prediction(
                building_id=building_id,
                prediction_type=prediction_type,
                predicted_value=point["predicted_value"],
                confidence_score=None,
                target_timestamp=point["target_timestamp"],
                model_version=model_version,
            )
            for point in points
        ]
        self.db.add_all(rows)
        self.db.commit()
        for row in rows:
            self.db.refresh(row)
        return [row.id for row in rows]

    # ---- public API --------------------------------------------------------
    def forecast_energy(
        self, building_id: int, horizon_hours: int = 1,
        origin: Optional[datetime] = None, persist: bool = False,
    ) -> Dict[str, Any]:
        forecaster = EnergyForecaster()
        points, resolved_origin, metadata = self._run(forecaster, building_id, horizon_hours, origin)
        tag = version_tag(forecaster.model_name)
        ids = self._persist(building_id, PREDICTION_TYPES["energy"], tag, points) if persist else []
        return {
            "building_id": building_id,
            "model_name": forecaster.model_name,
            "model_version": tag,
            "target": forecaster.target_col,
            "unit": forecaster.unit,
            "origin": resolved_origin,
            "horizon_hours": horizon_hours,
            "persisted": persist,
            "persisted_ids": ids,
            "points": points,
        }

    def predict_traffic(
        self, building_id: int, horizon_hours: int = 1,
        origin: Optional[datetime] = None, persist: bool = False,
    ) -> Dict[str, Any]:
        forecaster = TrafficPredictor()
        points, resolved_origin, metadata = self._run(forecaster, building_id, horizon_hours, origin)
        # Derive the congestion band from the predicted count.
        for point in points:
            point["congestion_level"] = forecaster.derive_congestion(
                building_id, point["predicted_value"]
            )
        tag = version_tag(forecaster.model_name)
        ids = self._persist(building_id, PREDICTION_TYPES["traffic"], tag, points) if persist else []
        return {
            "building_id": building_id,
            "model_name": forecaster.model_name,
            "model_version": tag,
            "target": forecaster.target_col,
            "unit": forecaster.unit,
            "origin": resolved_origin,
            "horizon_hours": horizon_hours,
            "persisted": persist,
            "persisted_ids": ids,
            "points": points,
        }

    def predict_air_quality(
        self, building_id: int, horizon_hours: int = 1,
        origin: Optional[datetime] = None, persist: bool = False,
    ) -> Dict[str, Any]:
        forecaster = AqiPredictor()
        points, resolved_origin, metadata = self._run(forecaster, building_id, horizon_hours, origin)
        tag = version_tag(forecaster.model_name)
        ids = self._persist(building_id, PREDICTION_TYPES["aqi"], tag, points) if persist else []
        return {
            "building_id": building_id,
            "model_name": forecaster.model_name,
            "model_version": tag,
            "target": forecaster.target_col,
            "unit": forecaster.unit,
            "origin": resolved_origin,
            "horizon_hours": horizon_hours,
            "persisted": persist,
            "persisted_ids": ids,
            "points": points,
        }

    def detect_energy_anomalies(
        self,
        start: datetime,
        end: datetime,
        building_id: Optional[int] = None,
        z_threshold: Optional[float] = None,
        limit: int = 100,
    ) -> Dict[str, Any]:
        if building_id is not None:
            self._ensure_building(building_id)
        if start >= end:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="start_time must be strictly earlier than end_time.",
            )
        result = EnergyAnomalyDetector().detect(
            self.db, start, end, building_id, z_threshold, limit
        )
        return {"start_time": start, "end_time": end, "building_id": building_id, **result}

    def list_models(self) -> List[Dict[str, Any]]:
        """Metadata for whichever models have actually been trained."""
        infos: List[Dict[str, Any]] = []
        for forecaster in (EnergyForecaster(), TrafficPredictor(), AqiPredictor()):
            try:
                meta = load_artifact(forecaster.model_name).metadata
            except FileNotFoundError:
                continue
            selected = meta.get("selected_estimator")
            test_metrics = (meta.get("metrics", {}).get(selected) or {}).get("test")
            infos.append(
                {
                    "model_name": meta["model_name"],
                    "model_version": meta["model_version"],
                    "version_tag": meta["version_tag"],
                    "target": meta["target"],
                    "unit": meta["unit"],
                    "selected_estimator": selected,
                    "trained_at": meta.get("saved_at"),
                    "rows_train": meta["rows_train"],
                    "rows_test": meta["rows_test"],
                    "n_features": meta["n_features"],
                    "test_metrics": test_metrics,
                    "skill_vs_seasonal_naive": meta.get("skill_vs_seasonal_naive"),
                    "data_note": meta.get("data_note"),
                }
            )
        return infos
