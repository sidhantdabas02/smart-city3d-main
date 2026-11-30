from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field

from .common import ORMBase, TimestampMixin


class PredictionBase(BaseModel):
    building_id: int
    prediction_type: str = Field(..., min_length=1, max_length=50)
    predicted_value: float
    # Not every prediction model reports a confidence score.
    confidence_score: Optional[float] = Field(None, ge=0, le=1)
    target_timestamp: datetime
    # NULL => seeded/demo row; "<model>:<version>" => produced by that model.
    model_version: Optional[str] = Field(None, max_length=50)


class PredictionCreate(PredictionBase):
    pass


class PredictionUpdate(BaseModel):
    prediction_type: Optional[str] = Field(None, min_length=1, max_length=50)
    predicted_value: Optional[float] = None
    confidence_score: Optional[float] = Field(None, ge=0, le=1)
    target_timestamp: Optional[datetime] = None


class PredictionResponse(PredictionBase, TimestampMixin, ORMBase):
    id: int
