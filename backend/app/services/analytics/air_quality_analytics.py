"""Air-quality analytics."""
from __future__ import annotations

from typing import List, Optional

from sqlalchemy import case, func, select

from app.models import AirQuality, Building
from app.schemas.analytics import (
    AirQualityKPI,
    AirQualityTrend,
    AirQualityTrendPoint,
    AqiCategoryItem,
    BuildingAirQualityComparison,
)

from .base import AnalyticsService, TimeRange

# Standard AQI bands. Kept in one place so the category shown on a dashboard
# and the category used in any later analysis can never drift apart.
AQI_CATEGORIES = (
    (50, "Good"),
    (100, "Moderate"),
    (150, "Unhealthy for Sensitive Groups"),
    (200, "Unhealthy"),
    (300, "Very Unhealthy"),
)
AQI_CATEGORY_HAZARDOUS = "Hazardous"
AQI_CATEGORY_ORDER = [name for _, name in AQI_CATEGORIES] + [AQI_CATEGORY_HAZARDOUS]


class AirQualityAnalyticsService(AnalyticsService):
    def _scoped(self, stmt, tr: TimeRange, building_id: Optional[int]):
        stmt = stmt.where(
            AirQuality.timestamp >= tr.start,
            AirQuality.timestamp < tr.end,
        )
        if building_id is not None:
            stmt = stmt.where(AirQuality.building_id == building_id)
        return stmt

    @staticmethod
    def _category_expression():
        """SQL CASE so categorisation happens in the database — no need to
        pull 14k rows into Python just to bucket them."""
        return case(
            *[(AirQuality.aqi <= bound, name) for bound, name in AQI_CATEGORIES],
            else_=AQI_CATEGORY_HAZARDOUS,
        )

    def kpis(self, tr: TimeRange, building_id: Optional[int] = None) -> AirQualityKPI:
        self.ensure_building_exists(building_id)

        row = self.db.execute(
            self._scoped(
                select(
                    func.avg(AirQuality.aqi),
                    func.max(AirQuality.aqi),
                    func.avg(AirQuality.pm2_5),
                    func.avg(AirQuality.pm10),
                    func.avg(AirQuality.co2_level),
                    func.count(),
                ),
                tr,
                building_id,
            )
        ).one()

        max_ts = self.db.scalar(
            self._scoped(select(AirQuality.timestamp), tr, building_id)
            .order_by(AirQuality.aqi.desc())
            .limit(1)
        )

        return AirQualityKPI(
            average_aqi=round(self._f(row[0]), 2),
            max_aqi=self._i(row[1]),
            max_aqi_timestamp=max_ts,
            average_pm2_5=round(self._f(row[2]), 2),
            average_pm10=round(self._f(row[3]), 2),
            average_co2_level=round(self._f(row[4]), 2),
            reading_count=self._i(row[5]),
        )

    def trend(
        self,
        tr: TimeRange,
        bucket: str,
        building_id: Optional[int] = None,
        limit: int = 500,
    ) -> AirQualityTrend:
        self.ensure_building_exists(building_id)
        b = self.bucket_column(bucket, AirQuality.timestamp).label("bucket")

        rows = self.db.execute(
            self._scoped(
                select(
                    b,
                    func.avg(AirQuality.aqi),
                    func.max(AirQuality.aqi),
                    func.avg(AirQuality.pm2_5),
                    func.avg(AirQuality.pm10),
                    func.count(),
                ),
                tr,
                building_id,
            )
            .group_by(b)
            .order_by(b)
            .limit(limit)
        ).all()

        return AirQualityTrend(
            time_range=tr.as_info(),
            bucket=bucket,
            building_id=building_id,
            points=[
                AirQualityTrendPoint(
                    bucket=r[0],
                    average_aqi=round(self._f(r[1]), 2),
                    max_aqi=self._i(r[2]),
                    average_pm2_5=round(self._f(r[3]), 2),
                    average_pm10=round(self._f(r[4]), 2),
                    reading_count=self._i(r[5]),
                )
                for r in rows
            ],
        )

    def category_distribution(
        self, tr: TimeRange, building_id: Optional[int] = None
    ) -> List[AqiCategoryItem]:
        self.ensure_building_exists(building_id)
        category = self._category_expression().label("category")

        rows = self.db.execute(
            self._scoped(select(category, func.count()), tr, building_id).group_by(category)
        ).all()

        counts = {r[0]: self._i(r[1]) for r in rows}
        total = sum(counts.values())
        # Emit in severity order, and only for bands that actually occurred.
        return [
            AqiCategoryItem(
                category=name,
                reading_count=counts[name],
                percentage=round(counts[name] / total * 100.0, 2) if total else 0.0,
            )
            for name in AQI_CATEGORY_ORDER
            if name in counts
        ]

    def by_building(self, tr: TimeRange, limit: int = 100) -> List[BuildingAirQualityComparison]:
        rows = self.db.execute(
            select(
                Building.id,
                Building.name,
                Building.building_type,
                func.avg(AirQuality.aqi),
                func.max(AirQuality.aqi),
                func.avg(AirQuality.pm2_5),
                func.avg(AirQuality.pm10),
                func.count(),
            )
            .join(AirQuality, AirQuality.building_id == Building.id)
            .where(AirQuality.timestamp >= tr.start, AirQuality.timestamp < tr.end)
            .group_by(Building.id, Building.name, Building.building_type)
            .order_by(func.avg(AirQuality.aqi).desc())
            .limit(limit)
        ).all()

        return [
            BuildingAirQualityComparison(
                building_id=r[0],
                name=r[1],
                building_type=r[2],
                average_aqi=round(self._f(r[3]), 2),
                max_aqi=self._i(r[4]),
                average_pm2_5=round(self._f(r[5]), 2),
                average_pm10=round(self._f(r[6]), 2),
                reading_count=self._i(r[7]),
            )
            for r in rows
        ]
