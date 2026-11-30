"""Traffic analytics."""
from __future__ import annotations

from typing import List, Optional

from sqlalchemy import func, select

from app.models import Building, TrafficReading
from app.schemas.analytics import (
    BuildingTrafficComparison,
    CongestionDistributionItem,
    PeakTrafficHour,
    TrafficKPI,
    TrafficTrend,
    TrafficTrendPoint,
)

from .base import AnalyticsService, TimeRange


class TrafficAnalyticsService(AnalyticsService):
    def _scoped(self, stmt, tr: TimeRange, building_id: Optional[int]):
        stmt = stmt.where(
            TrafficReading.timestamp >= tr.start,
            TrafficReading.timestamp < tr.end,
        )
        if building_id is not None:
            stmt = stmt.where(TrafficReading.building_id == building_id)
        return stmt

    def kpis(self, tr: TimeRange, building_id: Optional[int] = None) -> TrafficKPI:
        self.ensure_building_exists(building_id)

        row = self.db.execute(
            self._scoped(
                select(
                    func.sum(TrafficReading.vehicle_count),
                    func.avg(TrafficReading.average_speed),
                    func.max(TrafficReading.vehicle_count),
                    func.count(),
                ),
                tr,
                building_id,
            )
        ).one()

        peak_ts = self.db.scalar(
            self._scoped(select(TrafficReading.timestamp), tr, building_id)
            .order_by(TrafficReading.vehicle_count.desc())
            .limit(1)
        )

        # "Latest" congestion = most recent reading inside the window.
        latest = self.db.execute(
            self._scoped(
                select(TrafficReading.congestion_level, TrafficReading.timestamp),
                tr,
                building_id,
            )
            .order_by(TrafficReading.timestamp.desc())
            .limit(1)
        ).first()

        return TrafficKPI(
            total_vehicles=self._i(row[0]),
            average_speed=round(self._f(row[1]), 2),
            peak_vehicle_count=self._i(row[2]),
            peak_timestamp=peak_ts,
            latest_congestion=latest[0] if latest else None,
            latest_reading_at=latest[1] if latest else None,
            reading_count=self._i(row[3]),
        )

    def trend(
        self,
        tr: TimeRange,
        bucket: str,
        building_id: Optional[int] = None,
        limit: int = 500,
    ) -> TrafficTrend:
        self.ensure_building_exists(building_id)
        b = self.bucket_column(bucket, TrafficReading.timestamp).label("bucket")

        rows = self.db.execute(
            self._scoped(
                select(
                    b,
                    func.sum(TrafficReading.vehicle_count),
                    func.avg(TrafficReading.vehicle_count),
                    func.avg(TrafficReading.average_speed),
                    func.count(),
                ),
                tr,
                building_id,
            )
            .group_by(b)
            .order_by(b)
            .limit(limit)
        ).all()

        return TrafficTrend(
            time_range=tr.as_info(),
            bucket=bucket,
            building_id=building_id,
            points=[
                TrafficTrendPoint(
                    bucket=r[0],
                    total_vehicles=self._i(r[1]),
                    average_vehicles=round(self._f(r[2]), 2),
                    average_speed=round(self._f(r[3]), 2),
                    reading_count=self._i(r[4]),
                )
                for r in rows
            ],
        )

    def congestion_distribution(
        self, tr: TimeRange, building_id: Optional[int] = None
    ) -> List[CongestionDistributionItem]:
        """Whatever congestion_level values are actually stored — the column is
        a plain String, so this reports reality rather than assuming the
        low/medium/high vocabulary."""
        self.ensure_building_exists(building_id)

        rows = self.db.execute(
            self._scoped(
                select(
                    TrafficReading.congestion_level,
                    func.count(),
                    func.avg(TrafficReading.average_speed),
                    func.avg(TrafficReading.vehicle_count),
                ),
                tr,
                building_id,
            )
            .group_by(TrafficReading.congestion_level)
            .order_by(func.count().desc())
        ).all()

        total = sum(self._i(r[1]) for r in rows)
        return [
            CongestionDistributionItem(
                congestion_level=r[0],
                reading_count=self._i(r[1]),
                percentage=round(self._i(r[1]) / total * 100.0, 2) if total else 0.0,
                average_speed=round(self._f(r[2]), 2),
                average_vehicles=round(self._f(r[3]), 2),
            )
            for r in rows
        ]

    def peak_hours(
        self,
        tr: TimeRange,
        building_id: Optional[int] = None,
        limit: int = 24,
    ) -> List[PeakTrafficHour]:
        """Average volume per hour-of-day, busiest first — this is what makes
        rush hours visible."""
        self.ensure_building_exists(building_id)
        hour = func.extract("hour", TrafficReading.timestamp).label("hour")
        avg_vehicles = func.avg(TrafficReading.vehicle_count).label("avg_vehicles")

        rows = self.db.execute(
            self._scoped(
                select(hour, avg_vehicles, func.avg(TrafficReading.average_speed), func.count()),
                tr,
                building_id,
            )
            .group_by(hour)
            .order_by(avg_vehicles.desc())
            .limit(limit)
        ).all()

        return [
            PeakTrafficHour(
                hour=int(r[0]),
                average_vehicles=round(self._f(r[1]), 2),
                average_speed=round(self._f(r[2]), 2),
                reading_count=self._i(r[3]),
            )
            for r in rows
        ]

    def by_building(self, tr: TimeRange, limit: int = 100) -> List[BuildingTrafficComparison]:
        rows = self.db.execute(
            select(
                Building.id,
                Building.name,
                Building.building_type,
                func.sum(TrafficReading.vehicle_count),
                func.avg(TrafficReading.vehicle_count),
                func.avg(TrafficReading.average_speed),
                func.max(TrafficReading.vehicle_count),
                func.count(),
            )
            .join(TrafficReading, TrafficReading.building_id == Building.id)
            .where(TrafficReading.timestamp >= tr.start, TrafficReading.timestamp < tr.end)
            .group_by(Building.id, Building.name, Building.building_type)
            .order_by(func.sum(TrafficReading.vehicle_count).desc())
            .limit(limit)
        ).all()

        return [
            BuildingTrafficComparison(
                building_id=r[0],
                name=r[1],
                building_type=r[2],
                total_vehicles=self._i(r[3]),
                average_vehicles=round(self._f(r[4]), 2),
                average_speed=round(self._f(r[5]), 2),
                peak_vehicle_count=self._i(r[6]),
                reading_count=self._i(r[7]),
            )
            for r in rows
        ]
