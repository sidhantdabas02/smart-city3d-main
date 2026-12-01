from datetime import datetime
from typing import Optional

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.database import Base


class Alert(Base):
    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(primary_key=True)

    # Nullable on purpose: an alert can be building-specific (e.g. an energy
    # spike) or city-wide (e.g. a general air-quality advisory with no single
    # building responsible), so it must be able to exist without a building.
    building_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("buildings.id", ondelete="SET NULL"), nullable=True, index=True
    )

    alert_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    message: Mapped[str] = mapped_column(String(500), nullable=False)

    is_resolved: Mapped[bool] = mapped_column(
        default=False, nullable=False, index=True
    )
    # Null until the alert is actually resolved.
    resolved_at: Mapped[Optional[datetime]] = mapped_column(nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), nullable=False, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now(), nullable=False
    )

    building: Mapped[Optional["Building"]] = relationship(
        "Building", back_populates="alerts"
    )
