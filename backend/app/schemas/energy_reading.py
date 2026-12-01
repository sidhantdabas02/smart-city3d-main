from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field

from .common import ORMBase


class EnergyReadingBase(BaseModel):
    building_id: int
    timestamp: datetime
    energy_consumption: float = Field(..., ge=0)
    voltage: float = Field(..., gt=0)
    current: float = Field(..., ge=0)
    # 0-1 magnitude convention, not the signed -1..1 leading/lagging form.
    power_factor: float = Field(..., ge=0, le=1)


class EnergyReadingCreate(EnergyReadingBase):
    pass


class EnergyReadingUpdate(BaseModel):
    # building_id/timestamp identify the reading and are immutable after
    # creation; only the measured values can be corrected.
    energy_consumption: Optional[float] = Field(None, ge=0)
    voltage: Optional[float] = Field(None, gt=0)
    current: Optional[float] = Field(None, ge=0)
    power_factor: Optional[float] = Field(None, ge=0, le=1)


class EnergyReadingResponse(EnergyReadingBase, ORMBase):
    id: int
