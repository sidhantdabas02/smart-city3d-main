from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field

from .common import CreatedAtMixin, ORMBase

CongestionLevel = Literal["low", "medium", "high"]


class TrafficReadingBase(BaseModel):
    building_id: int
    timestamp: datetime
    vehicle_count: int = Field(..., ge=0)
    average_speed: float = Field(..., ge=0)
    congestion_level: CongestionLevel


class TrafficReadingCreate(TrafficReadingBase):
    pass


class TrafficReadingUpdate(BaseModel):
    vehicle_count: Optional[int] = Field(None, ge=0)
    average_speed: Optional[float] = Field(None, ge=0)
    congestion_level: Optional[CongestionLevel] = None


class TrafficReadingResponse(TrafficReadingBase, CreatedAtMixin, ORMBase):
    id: int
