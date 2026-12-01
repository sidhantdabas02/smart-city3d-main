"""Energy analytics. Every aggregation runs in PostgreSQL; only already-
reduced result rows (tens to hundreds) are materialised in Python."""
from __future__ import annotations

from typing import List, Optional

from sqlalchemy import case, distinct, func, select

from app.models import Building, EnergyReading
from app.schemas.analytics import (
    BuildingEnergyComparison,
    BuildingTypeEnergyComparison,
    EnergyKPI,
    EnergyPeakPeriod,
    EnergyTrend,
    EnergyTrendPoint,
)

from .base import AnalyticsService, TimeRange


class EnergyAnalyticsService(AnalyticsService):
    def _scoped(self, stmt, tr: TimeRange, building_id: Optional[int]):
        stmt = stmt.where(
            EnergyReading.timestamp >= tr.start,
            EnergyReading.timestamp < tr.end,
        )
        if building_id is not None:
            stmt = stmt.where(EnergyReading.building_id == building_id)
        return stmt

    def kpis(self, tr: TimeRange, building_id: Optional[int] = None) -> EnergyKPI:
        """Headline numbers in a single aggregate pass, plus one tiny lookup
        for the timestamp of the peak (an aggregate can return MAX(value) but
        not the row it came from)."""
        self.ensure_building_exists(building_id)

        row = self.db.execute(
            self._scoped(
                select(
                    func.sum(EnergyReading.energy_consumption),
                    func.avg(EnergyReading.energy_consumption),
                    func.max(EnergyReading.energy_consumption),
                    func.count(),
                    func.count(distinct(EnergyReading.building_id)),
                ),
                tr,
                building_id,
            )
        ).one()

        peak_ts = self.db.scalar(
            self._scoped(select(EnergyReading.timestamp), tr, building_id)
            .order_by(EnergyReading.energy_consumption.desc())
            .limit(1)
        )

        return EnergyKPI(
            total_consumption=round(self._f(row[0]), 3),
            average_consumption=round(self._f(row[1]), 3),
            peak_consumption=round(self._f(row[2]), 3),
            peak_timestamp=peak_ts,
            reading_count=self._i(row[3]),
            building_count=self._i(row[4]),
        )

    def trend(
        self,
        tr: TimeRange,
        bucket: str,
        building_id: Optional[int] = None,
        limit: int = 500,
    ) -> EnergyTrend:
        self.ensure_building_exists(building_id)
        b = self.bucket_column(bucket, EnergyReading.timestamp).label("bucket")

        rows = self.db.execute(
            self._scoped(
                select(
                    b,
                    func.sum(EnergyReading.energy_consumption),
                    func.avg(EnergyReading.energy_consumption),
                    func.count(),
                ),
                tr,
                building_id,
            )
            .group_by(b)
            .order_by(b)
            .limit(limit)
        ).all()

        return EnergyTrend(
            time_range=tr.as_info(),
            bucket=bucket,
            building_id=building_id,
            points=[
                EnergyTrendPoint(
                    bucket=r[0],
                    total_consumption=round(self._f(r[1]), 3),
                    average_consumption=round(self._f(r[2]), 3),
                    reading_count=self._i(r[3]),
                )
                for r in rows
            ],
        )

    def peak_periods(
        self,
        tr: TimeRange,
        bucket: str,
        building_id: Optional[int] = None,
        limit: int = 10,
    ) -> List[EnergyPeakPeriod]:
        """Highest-consumption buckets: same grouping as trend(), ordered by
        total consumption instead of by time."""
        self.ensure_building_exists(building_id)
        b = self.bucket_column(bucket, EnergyReading.timestamp).label("bucket")
        total = func.sum(EnergyReading.energy_consumption).label("total")

        rows = self.db.execute(
            self._scoped(
                select(b, total, func.avg(EnergyReading.energy_consumption), func.count()),
                tr,
                building_id,
            )
            .group_by(b)
            .order_by(total.desc())
            .limit(limit)
        ).all()

        return [
            EnergyPeakPeriod(
                bucket=r[0],
                total_consumption=round(self._f(r[1]), 3),
                average_consumption=round(self._f(r[2]), 3),
                reading_count=self._i(r[3]),
            )
            for r in rows
        ]

    # Energy intensity = mean kW / footprint m2, expressed in W/m2.
    #
    # NULLIF guards the division twice over. `Building.area` is NULL for the
    # 355 real buildings OpenStreetMap has never had a footprint traced for, and
    # NULLIF(area, 0) also turns a hypothetical zero into NULL rather than
    # letting PostgreSQL raise division_by_zero and fail the whole request.
    # Either way the quotient is NULL, avg() skips it, and the result is an
    # honest "unknown" instead of a fabricated number.
    @staticmethod
    def _intensity_expr():
        return func.avg(
            EnergyReading.energy_consumption / func.nullif(Building.area, 0.0) * 1000.0
        )

    @staticmethod
    def _round_optional(value, digits: int = 3):
        """Round only when there is something to round.

        Deliberately NOT `_f()`. Coercing a NULL intensity to 0.0 would place
        every unknown-footprint building at the top of an efficiency ranking,
        which is exactly backwards: we do not know how efficient they are.
        """
        return None if value is None else round(float(value), digits)

    def by_building(self, tr: TimeRange, limit: int = 100) -> List[BuildingEnergyComparison]:
        """Per-building totals. Also reports intensity (W/m2) so a large
        building is not automatically 'the worst' just for being large.

        Intensity is None for buildings with no known footprint — the client
        renders those as "unknown" rather than sorting them as efficient.
        """
        rows = self.db.execute(
            select(
                Building.id,
                Building.name,
                Building.building_type,
                Building.area,
                func.sum(EnergyReading.energy_consumption),
                func.avg(EnergyReading.energy_consumption),
                func.max(EnergyReading.energy_consumption),
                func.count(),
                self._intensity_expr(),
            )
            .join(EnergyReading, EnergyReading.building_id == Building.id)
            .where(EnergyReading.timestamp >= tr.start, EnergyReading.timestamp < tr.end)
            .group_by(Building.id, Building.name, Building.building_type, Building.area)
            .order_by(func.sum(EnergyReading.energy_consumption).desc())
            .limit(limit)
        ).all()

        return [
            BuildingEnergyComparison(
                building_id=r[0],
                name=r[1],
                building_type=r[2],
                area=self._round_optional(r[3], 2),
                total_consumption=round(self._f(r[4]), 3),
                average_consumption=round(self._f(r[5]), 3),
                peak_consumption=round(self._f(r[6]), 3),
                reading_count=self._i(r[7]),
                intensity_w_per_m2=self._round_optional(r[8]),
            )
            for r in rows
        ]

    def by_building_type(self, tr: TimeRange) -> List[BuildingTypeEnergyComparison]:
        """Grouped by whatever building_type values actually exist in the DB
        — nothing here hardcodes a category list, so `clinic` and `transport`
        appear without a code change.

        `buildings_with_area` is reported alongside the intensity because the
        average is taken over only those members that have a footprint. Without
        it, a type whose intensity came from 2 of 121 buildings would look just
        as well-evidenced as one measured across all of them.
        """
        intensity = self._intensity_expr()
        rows = self.db.execute(
            select(
                Building.building_type,
                func.count(distinct(Building.id)),
                func.sum(EnergyReading.energy_consumption),
                func.avg(EnergyReading.energy_consumption),
                func.max(EnergyReading.energy_consumption),
                func.count(),
                intensity,
                func.count(distinct(case((Building.area.is_not(None), Building.id)))),
            )
            .join(EnergyReading, EnergyReading.building_id == Building.id)
            .where(EnergyReading.timestamp >= tr.start, EnergyReading.timestamp < tr.end)
            .group_by(Building.building_type)
            # NULLS LAST matters: PostgreSQL sorts NULLs first under DESC, which
            # would put the least-known types at the top of the ranking.
            .order_by(intensity.desc().nullslast())
        ).all()

        return [
            BuildingTypeEnergyComparison(
                building_type=r[0],
                building_count=self._i(r[1]),
                total_consumption=round(self._f(r[2]), 3),
                average_consumption=round(self._f(r[3]), 3),
                peak_consumption=round(self._f(r[4]), 3),
                reading_count=self._i(r[5]),
                intensity_w_per_m2=self._round_optional(r[6]),
                buildings_with_area=self._i(r[7]),
            )
            for r in rows
        ]
