from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ORMBase(BaseModel):
    """Mixed into every *Response schema so it can be built directly from
    a SQLAlchemy ORM instance (Pydantic v2's replacement for orm_mode)."""

    model_config = ConfigDict(from_attributes=True)


class CreatedAtMixin(BaseModel):
    created_at: datetime


class TimestampMixin(CreatedAtMixin):
    updated_at: datetime
