"""Response schemas for the analytics API.

These are read-only projections built from SQL aggregate rows, not from ORM
instances, so they deliberately do NOT use ORMBase/from_attributes. Keeping
them separate from the CRUD schemas means the analytics contract can evolve
without touching the entity contracts.
"""
from datetime import datetime
from typing import Dict, List, Optional

from pydantic import BaseModel, Field


class TimeRangeInfo(BaseModel):
    """Echoes the window a result was computed over, so a client always knows
    what it is looking at even when it relied on server-side defaults."""

    start_time: datetime
    end_time: datetime


# --------------------------------------------------------------------------
# Energy
# --------------------------------------------------------------------------
class EnergyKPI(BaseModel):
    total_consumption: float = Field(..., description="Sum of energy_consumption (kW) in range.")
    average_consumption: float = Field(..., description="Mean reading value (kW).")
    peak_consumption: float = Field(..., description="Highest single reading (kW).")
    peak_timestamp: Optional[datetime] = Field(None, description="When the peak reading occurred.")
    reading_count: int
    building_count: int = Field(..., description="Distinct buildings contributing readings.")


class EnergyTrendPoint(BaseModel):
    bucket: datetime
    total_consumption: float
    average_consumption: float
    reading_count: int


class EnergyTrend(BaseModel):
    time_range: TimeRangeInfo
    bucket: str
    building_id: Optional[int] = None
    points: List[EnergyTrendPoint]


class EnergyPeakPeriod(BaseModel):
    bucket: datetime
    total_consumption: float
    average_consumption: float
    reading_count: int


class BuildingEnergyComparison(BaseModel):
    building_id: int
    name: str
    building_type: str
    # NULL when OpenStreetMap has no traced footprint for this building. Only
    # 136 of the 491 real buildings do, so this is the common case, not an edge
    # case, and it must never be rendered as 0.
    area: Optional[float] = None
    total_consumption: float
    average_consumption: float
    peak_consumption: float
    reading_count: int
    intensity_w_per_m2: Optional[float] = Field(
        None,
        description=(
            "Mean consumption normalised by floor area — lets buildings of "
            "different sizes be compared fairly. NULL when the building has no "
            "known footprint area; intensity is then unknown, not zero. A "
            "building with no area must not rank as the most efficient."
        ),
    )


class BuildingTypeEnergyComparison(BaseModel):
    building_type: str
    building_count: int
    total_consumption: float
    average_consumption: float
    peak_consumption: float
    reading_count: int
    intensity_w_per_m2: Optional[float] = None
    buildings_with_area: int = Field(
        0,
        description=(
            "How many buildings of this type actually contributed to "
            "intensity_w_per_m2. The rest have no OSM footprint and are "
            "excluded from that average."
        ),
    )


# --------------------------------------------------------------------------
# Traffic
# --------------------------------------------------------------------------
class TrafficKPI(BaseModel):
    total_vehicles: int
    average_speed: float
    peak_vehicle_count: int
    peak_timestamp: Optional[datetime] = None
    latest_congestion: Optional[str] = Field(None, description="congestion_level of the most recent reading in range.")
    latest_reading_at: Optional[datetime] = None
    reading_count: int


class TrafficTrendPoint(BaseModel):
    bucket: datetime
    total_vehicles: int
    average_vehicles: float
    average_speed: float
    reading_count: int


class TrafficTrend(BaseModel):
    time_range: TimeRangeInfo
    bucket: str
    building_id: Optional[int] = None
    points: List[TrafficTrendPoint]


class CongestionDistributionItem(BaseModel):
    congestion_level: str
    reading_count: int
    percentage: float
    average_speed: float
    average_vehicles: float


class PeakTrafficHour(BaseModel):
    hour: int = Field(..., ge=0, le=23, description="Hour of day, 0-23.")
    average_vehicles: float
    average_speed: float
    reading_count: int


class BuildingTrafficComparison(BaseModel):
    building_id: int
    name: str
    building_type: str
    total_vehicles: int
    average_vehicles: float
    average_speed: float
    peak_vehicle_count: int
    reading_count: int


# --------------------------------------------------------------------------
# Air quality
# --------------------------------------------------------------------------
class AirQualityKPI(BaseModel):
    average_aqi: float
    max_aqi: int
    max_aqi_timestamp: Optional[datetime] = None
    average_pm2_5: float
    average_pm10: float
    average_co2_level: float
    reading_count: int


class AirQualityTrendPoint(BaseModel):
    bucket: datetime
    average_aqi: float
    max_aqi: int
    average_pm2_5: float
    average_pm10: float
    reading_count: int


class AirQualityTrend(BaseModel):
    time_range: TimeRangeInfo
    bucket: str
    building_id: Optional[int] = None
    points: List[AirQualityTrendPoint]


class AqiCategoryItem(BaseModel):
    category: str
    reading_count: int
    percentage: float


class BuildingAirQualityComparison(BaseModel):
    building_id: int
    name: str
    building_type: str
    average_aqi: float
    max_aqi: int
    average_pm2_5: float
    average_pm10: float
    reading_count: int


# --------------------------------------------------------------------------
# Cross-domain
# --------------------------------------------------------------------------
class CongestionAirQualityItem(BaseModel):
    congestion_level: str
    average_aqi: float
    average_pm2_5: float
    average_vehicles: float
    sample_size: int


class TrafficAirQualityAssociation(BaseModel):
    time_range: TimeRangeInfo
    by_congestion_level: List[CongestionAirQualityItem]
    correlation_vehicles_vs_aqi: Optional[float] = Field(
        None,
        description="Pearson correlation between vehicle_count and aqi over paired readings (-1..1).",
    )
    sample_size: int
    note: str = Field(
        default=(
            "This is a statistical association between co-timed traffic and air-quality "
            "readings. It does not establish that traffic causes AQI changes; other "
            "factors (weather, season, industrial activity) are not controlled for."
        )
    )


# --------------------------------------------------------------------------
# Alerts
# --------------------------------------------------------------------------
class AlertListItem(BaseModel):
    id: int
    building_id: Optional[int] = None
    alert_type: str
    severity: str
    message: str
    is_resolved: bool
    created_at: datetime
    resolved_at: Optional[datetime] = None


class AlertSummary(BaseModel):
    time_range: TimeRangeInfo
    total: int
    open_count: int
    resolved_count: int
    building_specific_count: int
    citywide_count: int
    by_severity: Dict[str, int]
    by_type: Dict[str, int]
    recent: List[AlertListItem]


# --------------------------------------------------------------------------
# Dashboard
# --------------------------------------------------------------------------
class DashboardResponse(BaseModel):
    time_range: TimeRangeInfo
    buildings: int
    energy: EnergyKPI
    traffic: TrafficKPI
    air_quality: AirQualityKPI
    alerts: AlertSummary
