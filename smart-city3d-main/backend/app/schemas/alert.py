from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field

from .common import ORMBase, TimestampMixin

AlertSeverity = Literal["low", "medium", "high", "critical"]


class AlertBase(BaseModel):
    # Nullable: an alert may be building-specific or city-wide.
    building_id: Optional[int] = None
    alert_type: str = Field(..., min_length=1, max_length=50)
    severity: AlertSeverity
    message: str = Field(..., min_length=1, max_length=500)


class AlertCreate(AlertBase):
    pass


class AlertUpdate(BaseModel):
    alert_type: Optional[str] = Field(None, min_length=1, max_length=50)
    severity: Optional[AlertSeverity] = None
    message: Optional[str] = Field(None, min_length=1, max_length=500)
    is_resolved: Optional[bool] = None
    resolved_at: Optional[datetime] = None


class AlertResponse(AlertBase, TimestampMixin, ORMBase):
    id: int
    is_resolved: bool
    resolved_at: Optional[datetime] = None
