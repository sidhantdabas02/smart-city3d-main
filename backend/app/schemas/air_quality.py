from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field

from .common import CreatedAtMixin, ORMBase


class AirQualityBase(BaseModel):
    building_id: int
    timestamp: datetime
    aqi: int = Field(..., ge=0, le=500)
    pm2_5: float = Field(..., ge=0)
    pm10: float = Field(..., ge=0)
    co2_level: float = Field(..., ge=0)


class AirQualityCreate(AirQualityBase):
    pass


class AirQualityUpdate(BaseModel):
    aqi: Optional[int] = Field(None, ge=0, le=500)
    pm2_5: Optional[float] = Field(None, ge=0)
    pm10: Optional[float] = Field(None, ge=0)
    co2_level: Optional[float] = Field(None, ge=0)


class AirQualityResponse(AirQualityBase, CreatedAtMixin, ORMBase):
    id: int
