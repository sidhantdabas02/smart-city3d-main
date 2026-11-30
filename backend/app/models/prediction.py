from datetime import datetime
from typing import Optional

from sqlalchemy import Float, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.database import Base


class Prediction(Base):
    __tablename__ = "predictions"
    __table_args__ = (
        Index(
            "ix_predictions_building_id_target_timestamp",
            "building_id",
            "target_timestamp",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    building_id: Mapped[int] = mapped_column(
        ForeignKey("buildings.id", ondelete="CASCADE"), nullable=False, index=True
    )

    prediction_type: Mapped[str] = mapped_column(
        String(50), nullable=False, index=True
    )
    predicted_value: Mapped[float] = mapped_column(Float, nullable=False)
    # Not every prediction model reports a confidence score, so this stays optional.
    confidence_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # The point in time the prediction is FOR (as opposed to created_at,
    # which is when the prediction was generated).
    target_timestamp: Mapped[datetime] = mapped_column(nullable=False, index=True)

    # Provenance. NULL means the row predates the ML layer (i.e. a seeded/demo
    # prediction from scripts/seed_database.py). A value such as
    # "energy_forecaster:v1" means a named, versioned model produced it, which
    # both separates real inference from demo data and records which model to
    # blame for a given number.
    model_version: Mapped[Optional[str]] = mapped_column(
        String(50), nullable=True, index=True
    )

    created_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now(), nullable=False
    )

    building: Mapped["Building"] = relationship(
        "Building", back_populates="predictions"
    )
