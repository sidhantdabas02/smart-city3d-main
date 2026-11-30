"""Dashboard analytics: one call that returns the headline numbers.

This service deliberately owns no SQL of its own beyond a building count. It
composes the per-domain KPI methods, so the number on the dashboard and the
number on the dedicated energy/traffic/AQI endpoint can never disagree.
"""
from __future__ import annotations

from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Building
from app.schemas.analytics import DashboardResponse

from .air_quality_analytics import AirQualityAnalyticsService
from .alert_analytics import AlertAnalyticsService
from .base import AnalyticsService, TimeRange
from .energy_analytics import EnergyAnalyticsService
from .traffic_analytics import TrafficAnalyticsService


class DashboardAnalyticsService(AnalyticsService):
    def __init__(self, db: Session):
        super().__init__(db)
        self.energy = EnergyAnalyticsService(db)
        self.traffic = TrafficAnalyticsService(db)
        self.air_quality = AirQualityAnalyticsService(db)
        self.alerts = AlertAnalyticsService(db)

    def overview(
        self,
        tr: TimeRange,
        building_id: Optional[int] = None,
        recent_alert_limit: int = 5,
    ) -> DashboardResponse:
        self.ensure_building_exists(building_id)

        building_count = (
            1
            if building_id is not None
            else self._i(self.db.scalar(select(func.count()).select_from(Building)))
        )

        return DashboardResponse(
            time_range=tr.as_info(),
            buildings=building_count,
            energy=self.energy.kpis(tr, building_id),
            traffic=self.traffic.kpis(tr, building_id),
            air_quality=self.air_quality.kpis(tr, building_id),
            alerts=self.alerts.summary(tr, building_id, recent_limit=recent_alert_limit),
        )
