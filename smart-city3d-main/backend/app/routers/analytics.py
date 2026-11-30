"""Read-only analytics endpoints.

Every route body is a single delegating call: parameter validation happens in
FastAPI (Query constraints) and in `resolve_time_range`, and all computation
happens in the analytics services. No SQL and no arithmetic lives here.
"""
from datetime import datetime
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.analytics import (
    AirQualityKPI,
    AirQualityTrend,
    AlertSummary,
    AqiCategoryItem,
    BuildingAirQualityComparison,
    BuildingEnergyComparison,
    BuildingTrafficComparison,
    BuildingTypeEnergyComparison,
    CongestionDistributionItem,
    DashboardResponse,
    EnergyKPI,
    EnergyPeakPeriod,
    EnergyTrend,
    PeakTrafficHour,
    TrafficAirQualityAssociation,
    TrafficKPI,
    TrafficTrend,
)
from app.services.analytics import (
    AirQualityAnalyticsService,
    AlertAnalyticsService,
    CrossDomainAnalyticsService,
    DashboardAnalyticsService,
    EnergyAnalyticsService,
    TimeRange,
    TrafficAnalyticsService,
    resolve_time_range,
)

router = APIRouter(prefix="/analytics", tags=["Analytics"])

# Shared query parameters -----------------------------------------------------
BuildingIdQuery = Query(None, ge=1, description="Restrict results to one building.")
BucketQuery = Query("hour", description="Time bucket granularity.")
TrendLimitQuery = Query(500, ge=1, le=5000, description="Maximum number of points returned.")
ListLimitQuery = Query(100, ge=1, le=500, description="Maximum number of rows returned.")


def time_range(
    start_time: Optional[datetime] = Query(
        None, description="ISO start (inclusive). Defaults to 30 days before end_time."
    ),
    end_time: Optional[datetime] = Query(
        None, description="ISO end (exclusive). Defaults to now (UTC)."
    ),
) -> TimeRange:
    """Validates start < end and caps the span; shared by every endpoint."""
    return resolve_time_range(start_time, end_time)


# Energy ----------------------------------------------------------------------
@router.get(
    "/energy/kpis",
    response_model=EnergyKPI,
    status_code=status.HTTP_200_OK,
    summary="Energy KPIs",
    description="Total, average and peak consumption with the peak timestamp.",
)
def energy_kpis(
    tr: TimeRange = Depends(time_range),
    building_id: Optional[int] = BuildingIdQuery,
    db: Session = Depends(get_db),
):
    return EnergyAnalyticsService(db).kpis(tr, building_id)


@router.get(
    "/energy/trend",
    response_model=EnergyTrend,
    summary="Energy trend",
    description="Consumption aggregated per hour or per day.",
)
def energy_trend(
    tr: TimeRange = Depends(time_range),
    bucket: Literal["hour", "day"] = BucketQuery,
    building_id: Optional[int] = BuildingIdQuery,
    limit: int = TrendLimitQuery,
    db: Session = Depends(get_db),
):
    return EnergyAnalyticsService(db).trend(tr, bucket, building_id, limit)


@router.get(
    "/energy/peak-periods",
    response_model=List[EnergyPeakPeriod],
    summary="Peak energy periods",
    description="Highest-consumption time buckets, highest first.",
)
def energy_peak_periods(
    tr: TimeRange = Depends(time_range),
    bucket: Literal["hour", "day"] = BucketQuery,
    building_id: Optional[int] = BuildingIdQuery,
    limit: int = Query(10, ge=1, le=100),
    db: Session = Depends(get_db),
):
    return EnergyAnalyticsService(db).peak_periods(tr, bucket, building_id, limit)


@router.get(
    "/energy/by-building",
    response_model=List[BuildingEnergyComparison],
    summary="Energy comparison across buildings",
    description="Per-building totals plus area-normalised intensity (W/m2).",
)
def energy_by_building(
    tr: TimeRange = Depends(time_range),
    limit: int = ListLimitQuery,
    db: Session = Depends(get_db),
):
    return EnergyAnalyticsService(db).by_building(tr, limit)


@router.get(
    "/energy/by-building-type",
    response_model=List[BuildingTypeEnergyComparison],
    summary="Energy comparison across building types",
    description="Grouped by the building_type values present in the database.",
)
def energy_by_building_type(
    tr: TimeRange = Depends(time_range),
    db: Session = Depends(get_db),
):
    return EnergyAnalyticsService(db).by_building_type(tr)


# Traffic ---------------------------------------------------------------------
@router.get(
    "/traffic/kpis",
    response_model=TrafficKPI,
    summary="Traffic KPIs",
    description="Volume, average speed, peak count and latest congestion level.",
)
def traffic_kpis(
    tr: TimeRange = Depends(time_range),
    building_id: Optional[int] = BuildingIdQuery,
    db: Session = Depends(get_db),
):
    return TrafficAnalyticsService(db).kpis(tr, building_id)


@router.get(
    "/traffic/trend",
    response_model=TrafficTrend,
    summary="Traffic trend",
    description="Vehicle volume and average speed per hour or per day.",
)
def traffic_trend(
    tr: TimeRange = Depends(time_range),
    bucket: Literal["hour", "day"] = BucketQuery,
    building_id: Optional[int] = BuildingIdQuery,
    limit: int = TrendLimitQuery,
    db: Session = Depends(get_db),
):
    return TrafficAnalyticsService(db).trend(tr, bucket, building_id, limit)


@router.get(
    "/traffic/congestion-distribution",
    response_model=List[CongestionDistributionItem],
    summary="Congestion distribution",
    description="Reading counts and share per congestion level.",
)
def traffic_congestion_distribution(
    tr: TimeRange = Depends(time_range),
    building_id: Optional[int] = BuildingIdQuery,
    db: Session = Depends(get_db),
):
    return TrafficAnalyticsService(db).congestion_distribution(tr, building_id)


@router.get(
    "/traffic/peak-hours",
    response_model=List[PeakTrafficHour],
    summary="Peak traffic hours",
    description="Average volume per hour of day, busiest first (rush-hour view).",
)
def traffic_peak_hours(
    tr: TimeRange = Depends(time_range),
    building_id: Optional[int] = BuildingIdQuery,
    limit: int = Query(24, ge=1, le=24),
    db: Session = Depends(get_db),
):
    return TrafficAnalyticsService(db).peak_hours(tr, building_id, limit)


@router.get(
    "/traffic/by-building",
    response_model=List[BuildingTrafficComparison],
    summary="Traffic comparison across buildings",
)
def traffic_by_building(
    tr: TimeRange = Depends(time_range),
    limit: int = ListLimitQuery,
    db: Session = Depends(get_db),
):
    return TrafficAnalyticsService(db).by_building(tr, limit)


# Air quality -----------------------------------------------------------------
@router.get(
    "/air-quality/kpis",
    response_model=AirQualityKPI,
    summary="Air-quality KPIs",
    description="Average/max AQI plus mean PM2.5, PM10 and CO2.",
)
def air_quality_kpis(
    tr: TimeRange = Depends(time_range),
    building_id: Optional[int] = BuildingIdQuery,
    db: Session = Depends(get_db),
):
    return AirQualityAnalyticsService(db).kpis(tr, building_id)


@router.get(
    "/air-quality/trend",
    response_model=AirQualityTrend,
    summary="Air-quality trend",
    description="AQI, PM2.5 and PM10 aggregated per hour or per day.",
)
def air_quality_trend(
    tr: TimeRange = Depends(time_range),
    bucket: Literal["hour", "day"] = BucketQuery,
    building_id: Optional[int] = BuildingIdQuery,
    limit: int = TrendLimitQuery,
    db: Session = Depends(get_db),
):
    return AirQualityAnalyticsService(db).trend(tr, bucket, building_id, limit)


@router.get(
    "/air-quality/categories",
    response_model=List[AqiCategoryItem],
    summary="AQI category distribution",
    description="Share of readings per standard AQI band (Good .. Hazardous).",
)
def air_quality_categories(
    tr: TimeRange = Depends(time_range),
    building_id: Optional[int] = BuildingIdQuery,
    db: Session = Depends(get_db),
):
    return AirQualityAnalyticsService(db).category_distribution(tr, building_id)


@router.get(
    "/air-quality/by-building",
    response_model=List[BuildingAirQualityComparison],
    summary="Air-quality comparison across buildings",
)
def air_quality_by_building(
    tr: TimeRange = Depends(time_range),
    limit: int = ListLimitQuery,
    db: Session = Depends(get_db),
):
    return AirQualityAnalyticsService(db).by_building(tr, limit)


# Cross-domain ----------------------------------------------------------------
@router.get(
    "/cross/traffic-vs-air-quality",
    response_model=TrafficAirQualityAssociation,
    summary="Traffic and air-quality association",
    description=(
        "Mean AQI per congestion level plus the Pearson correlation between "
        "vehicle count and AQI over co-timed readings. Association only, not causation."
    ),
)
def traffic_vs_air_quality(
    tr: TimeRange = Depends(time_range),
    building_id: Optional[int] = BuildingIdQuery,
    db: Session = Depends(get_db),
):
    return CrossDomainAnalyticsService(db).traffic_vs_air_quality(tr, building_id)


# Alerts ----------------------------------------------------------------------
@router.get(
    "/alerts/summary",
    response_model=AlertSummary,
    summary="Alert summary",
    description="Totals, severity/type breakdown, open vs resolved, city-wide vs building-specific.",
)
def alerts_summary(
    tr: TimeRange = Depends(time_range),
    building_id: Optional[int] = BuildingIdQuery,
    recent_limit: int = Query(10, ge=1, le=100),
    db: Session = Depends(get_db),
):
    return AlertAnalyticsService(db).summary(tr, building_id, recent_limit)


# Dashboard -------------------------------------------------------------------
@router.get(
    "/dashboard",
    response_model=DashboardResponse,
    summary="Dashboard overview",
    description="All headline KPIs across energy, traffic, air quality and alerts in one response.",
)
def dashboard(
    tr: TimeRange = Depends(time_range),
    building_id: Optional[int] = BuildingIdQuery,
    recent_alert_limit: int = Query(5, ge=1, le=50),
    db: Session = Depends(get_db),
):
    return DashboardAnalyticsService(db).overview(tr, building_id, recent_alert_limit)
