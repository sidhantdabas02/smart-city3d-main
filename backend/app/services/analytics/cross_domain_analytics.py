"""Cross-domain analytics: relationships that span more than one sensor table.

Scope note: "energy by building type" lives in EnergyAnalyticsService and
"traffic by hour of day" lives in TrafficAnalyticsService.peak_hours(). They
are single-domain groupings, so they are not duplicated here — this module
only owns questions that genuinely require joining two domains.
"""
from __future__ import annotations

from typing import Optional

from sqlalchemy import Float, cast, func, select

from app.models import AirQuality, TrafficReading
from app.schemas.analytics import (
    CongestionAirQualityItem,
    TrafficAirQualityAssociation,
)

from .base import AnalyticsService, TimeRange


class CrossDomainAnalyticsService(AnalyticsService):
    def traffic_vs_air_quality(
        self, tr: TimeRange, building_id: Optional[int] = None
    ) -> TrafficAirQualityAssociation:
        """Pair each traffic reading with the air-quality reading taken at the
        same building and instant, then summarise AQI per congestion level.

        The join is on (building_id, timestamp), which both tables index as a
        composite, so PostgreSQL can match them without scanning either table
        in full. Aggregation and the correlation are both computed in the
        database; nothing is pulled into Python except the handful of
        result rows.
        """
        self.ensure_building_exists(building_id)

        join_cond = (AirQuality.building_id == TrafficReading.building_id) & (
            AirQuality.timestamp == TrafficReading.timestamp
        )

        def scoped(stmt):
            # select_from is required: the correlation query selects only
            # aggregates spanning both tables, so SQLAlchemy cannot infer the
            # left side of the join from the selected columns alone.
            stmt = stmt.select_from(TrafficReading).join(AirQuality, join_cond).where(
                TrafficReading.timestamp >= tr.start,
                TrafficReading.timestamp < tr.end,
            )
            if building_id is not None:
                stmt = stmt.where(TrafficReading.building_id == building_id)
            return stmt

        rows = self.db.execute(
            scoped(
                select(
                    TrafficReading.congestion_level,
                    func.avg(AirQuality.aqi),
                    func.avg(AirQuality.pm2_5),
                    func.avg(TrafficReading.vehicle_count),
                    func.count(),
                )
            )
            .group_by(TrafficReading.congestion_level)
            .order_by(func.avg(AirQuality.aqi))
        ).all()

        # Pearson correlation, computed by PostgreSQL's corr() aggregate.
        stats = self.db.execute(
            scoped(
                select(
                    func.corr(
                        cast(AirQuality.aqi, Float),
                        cast(TrafficReading.vehicle_count, Float),
                    ),
                    func.count(),
                )
            )
        ).one()

        correlation = None if stats[0] is None else round(float(stats[0]), 4)

        return TrafficAirQualityAssociation(
            time_range=tr.as_info(),
            by_congestion_level=[
                CongestionAirQualityItem(
                    congestion_level=r[0],
                    average_aqi=round(self._f(r[1]), 2),
                    average_pm2_5=round(self._f(r[2]), 2),
                    average_vehicles=round(self._f(r[3]), 2),
                    sample_size=self._i(r[4]),
                )
                for r in rows
            ],
            correlation_vehicles_vs_aqi=correlation,
            sample_size=self._i(stats[1]),
        )
