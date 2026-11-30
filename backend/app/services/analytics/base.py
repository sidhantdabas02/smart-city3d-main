"""Shared plumbing for the analytics services.

Analytics is read-only aggregation, which is a different job from BaseService's
per-row CRUD, so it does not inherit from it. It does follow the same two
project conventions: construct with a Session, and return Pydantic schemas
rather than ORM rows or raw tuples.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Building
from app.schemas.analytics import TimeRangeInfo

# Guard rails so an analytics call can never turn into an unbounded scan.
DEFAULT_RANGE_DAYS = 30
MAX_RANGE_DAYS = 366
BUCKET_HOUR = "hour"
BUCKET_DAY = "day"


@dataclass(frozen=True)
class TimeRange:
    start: datetime
    end: datetime

    def as_info(self) -> TimeRangeInfo:
        return TimeRangeInfo(start_time=self.start, end_time=self.end)


def _to_naive_utc(value: datetime) -> datetime:
    """The model columns are DateTime without timezone, so an aware datetime
    from a query string would raise on comparison. Normalise to naive UTC."""
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def resolve_time_range(
    start_time: Optional[datetime] = None,
    end_time: Optional[datetime] = None,
) -> TimeRange:
    """Resolve and validate an optional window into a concrete one.

    Defaults to the last DEFAULT_RANGE_DAYS so a caller that passes nothing
    still gets a bounded query instead of the whole table.
    """
    end = _to_naive_utc(end_time) if end_time else datetime.utcnow()
    start = _to_naive_utc(start_time) if start_time else end - timedelta(days=DEFAULT_RANGE_DAYS)

    if start >= end:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="start_time must be strictly earlier than end_time.",
        )
    if (end - start) > timedelta(days=MAX_RANGE_DAYS):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Requested range exceeds the maximum of {MAX_RANGE_DAYS} days.",
        )
    return TimeRange(start=start, end=end)


class AnalyticsService:
    """Base for the per-domain analytics services."""

    def __init__(self, db: Session):
        self.db = db

    def ensure_building_exists(self, building_id: Optional[int]) -> None:
        """404 on an unknown building rather than silently returning empty
        results, which would look like 'this building has no data'."""
        if building_id is None:
            return
        exists = self.db.scalar(select(Building.id).where(Building.id == building_id))
        if exists is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Building with id={building_id} not found",
            )

    @staticmethod
    def bucket_column(bucket: str, column):
        """date_trunc in PostgreSQL, so grouping happens in the database
        rather than by pulling rows into Python."""
        return func.date_trunc(bucket, column)

    @staticmethod
    def _f(value, default: float = 0.0) -> float:
        """SQL aggregates return NULL over an empty set; coerce to a number."""
        return default if value is None else float(value)

    @staticmethod
    def _i(value, default: int = 0) -> int:
        return default if value is None else int(value)
