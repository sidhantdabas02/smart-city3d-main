"""SQL -> DataFrame loaders for the ML layer.

Training loads a full history (tens of thousands of rows) because that is what
training needs. Inference deliberately loads only the short recent window the
lag features require, so an API request never scans the whole table.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AirQuality, Building, EnergyReading, TrafficReading

# Enough history to satisfy the largest lag (24h) plus the largest rolling
# window (24h), with headroom for gaps.
INFERENCE_LOOKBACK_HOURS = 24 * 4


def _read(session: Session, stmt) -> pd.DataFrame:
    return pd.read_sql(stmt, session.connection())


def _energy_stmt():
    return (
        select(
            EnergyReading.building_id,
            EnergyReading.timestamp,
            EnergyReading.energy_consumption,
            EnergyReading.voltage,
            EnergyReading.power_factor,
            Building.building_type,
            Building.area,
            Building.floors,
        )
        .join(Building, Building.id == EnergyReading.building_id)
    )


def _traffic_stmt():
    return (
        select(
            TrafficReading.building_id,
            TrafficReading.timestamp,
            TrafficReading.vehicle_count,
            TrafficReading.average_speed,
            TrafficReading.congestion_level,
            Building.building_type,
            Building.area,
            Building.floors,
        )
        .join(Building, Building.id == TrafficReading.building_id)
    )


def _aqi_stmt():
    """Air quality joined to same-hour traffic.

    The traffic columns are only ever consumed as LAGGED features (see
    aqi_predictor); joining them here just puts them on the same row so the
    lagging code can shift them.
    """
    return (
        select(
            AirQuality.building_id,
            AirQuality.timestamp,
            AirQuality.aqi,
            AirQuality.pm2_5,
            AirQuality.pm10,
            AirQuality.co2_level,
            TrafficReading.vehicle_count,
            Building.building_type,
            Building.area,
            Building.floors,
        )
        .join(Building, Building.id == AirQuality.building_id)
        .join(
            TrafficReading,
            (TrafficReading.building_id == AirQuality.building_id)
            & (TrafficReading.timestamp == AirQuality.timestamp),
            isouter=True,
        )
    )


def _finalise(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    return df.sort_values(["building_id", "timestamp"]).reset_index(drop=True)


# --- training loaders -------------------------------------------------------
def load_energy_frame(session: Session) -> pd.DataFrame:
    return _finalise(_read(session, _energy_stmt()))


def load_traffic_frame(session: Session) -> pd.DataFrame:
    return _finalise(_read(session, _traffic_stmt()))


def load_aqi_frame(session: Session) -> pd.DataFrame:
    return _finalise(_read(session, _aqi_stmt()))


# --- inference loaders ------------------------------------------------------
def _recent(session: Session, stmt, ts_column, building_id: int, before: datetime,
            lookback_hours: int = INFERENCE_LOOKBACK_HOURS) -> pd.DataFrame:
    start = before - timedelta(hours=lookback_hours)
    stmt = stmt.where(ts_column >= start, ts_column <= before).order_by(ts_column)
    # building_id filter is applied on the fact table's own column by caller
    return _finalise(_read(session, stmt))


def load_recent_energy(session: Session, building_id: int, before: datetime,
                       lookback_hours: int = INFERENCE_LOOKBACK_HOURS) -> pd.DataFrame:
    stmt = _energy_stmt().where(EnergyReading.building_id == building_id)
    return _recent(session, stmt, EnergyReading.timestamp, building_id, before, lookback_hours)


def load_recent_traffic(session: Session, building_id: int, before: datetime,
                        lookback_hours: int = INFERENCE_LOOKBACK_HOURS) -> pd.DataFrame:
    stmt = _traffic_stmt().where(TrafficReading.building_id == building_id)
    return _recent(session, stmt, TrafficReading.timestamp, building_id, before, lookback_hours)


def load_recent_aqi(session: Session, building_id: int, before: datetime,
                    lookback_hours: int = INFERENCE_LOOKBACK_HOURS) -> pd.DataFrame:
    stmt = _aqi_stmt().where(AirQuality.building_id == building_id)
    return _recent(session, stmt, AirQuality.timestamp, building_id, before, lookback_hours)


def latest_timestamp(session: Session, building_id: Optional[int] = None) -> Optional[datetime]:
    """Most recent energy reading, used as the default forecast origin."""
    stmt = select(EnergyReading.timestamp).order_by(EnergyReading.timestamp.desc()).limit(1)
    if building_id is not None:
        stmt = stmt.where(EnergyReading.building_id == building_id)
    return session.scalar(stmt)
