"""Alert analytics: operational summary of what the platform is flagging."""
from __future__ import annotations

from typing import Optional

from sqlalchemy import func, select

from app.models import Alert
from app.schemas.analytics import AlertListItem, AlertSummary

from .base import AnalyticsService, TimeRange


class AlertAnalyticsService(AnalyticsService):
    def _scoped(self, stmt, tr: TimeRange, building_id: Optional[int]):
        stmt = stmt.where(Alert.created_at >= tr.start, Alert.created_at < tr.end)
        if building_id is not None:
            stmt = stmt.where(Alert.building_id == building_id)
        return stmt

    def summary(
        self,
        tr: TimeRange,
        building_id: Optional[int] = None,
        recent_limit: int = 10,
    ) -> AlertSummary:
        """Counts come from grouped aggregates rather than from loading rows;
        only the small `recent` list actually fetches records."""
        self.ensure_building_exists(building_id)

        # Totals, open/resolved split, and building-specific vs city-wide,
        # all in one pass using FILTER-style conditional aggregates.
        totals = self.db.execute(
            self._scoped(
                select(
                    func.count(),
                    func.count().filter(Alert.is_resolved.is_(False)),
                    func.count().filter(Alert.is_resolved.is_(True)),
                    func.count().filter(Alert.building_id.isnot(None)),
                    func.count().filter(Alert.building_id.is_(None)),
                ),
                tr,
                building_id,
            )
        ).one()

        severity_rows = self.db.execute(
            self._scoped(select(Alert.severity, func.count()), tr, building_id)
            .group_by(Alert.severity)
            .order_by(func.count().desc())
        ).all()

        type_rows = self.db.execute(
            self._scoped(select(Alert.alert_type, func.count()), tr, building_id)
            .group_by(Alert.alert_type)
            .order_by(func.count().desc())
        ).all()

        recent = self.db.execute(
            self._scoped(select(Alert), tr, building_id)
            .order_by(Alert.created_at.desc())
            .limit(recent_limit)
        ).scalars().all()

        return AlertSummary(
            time_range=tr.as_info(),
            total=self._i(totals[0]),
            open_count=self._i(totals[1]),
            resolved_count=self._i(totals[2]),
            building_specific_count=self._i(totals[3]),
            citywide_count=self._i(totals[4]),
            by_severity={r[0]: self._i(r[1]) for r in severity_rows},
            by_type={r[0]: self._i(r[1]) for r in type_rows},
            recent=[
                AlertListItem(
                    id=a.id,
                    building_id=a.building_id,
                    alert_type=a.alert_type,
                    severity=a.severity,
                    message=a.message,
                    is_resolved=a.is_resolved,
                    created_at=a.created_at,
                    resolved_at=a.resolved_at,
                )
                for a in recent
            ],
        )
