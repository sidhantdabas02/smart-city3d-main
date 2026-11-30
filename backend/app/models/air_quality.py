from datetime import datetime

from sqlalchemy import Float, ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.database import Base


class AirQuality(Base):
    __tablename__ = "air_quality_readings"
    __table_args__ = (
        Index(
            "ix_air_quality_readings_building_id_timestamp",
            "building_id",
            "timestamp",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    building_id: Mapped[int] = mapped_column(
        ForeignKey("buildings.id", ondelete="CASCADE"), nullable=False, index=True
    )

    timestamp: Mapped[datetime] = mapped_column(
        default=datetime.utcnow, nullable=False, index=True
    )
    aqi: Mapped[int] = mapped_column(nullable=False)
    pm2_5: Mapped[float] = mapped_column(Float, nullable=False)
    pm10: Mapped[float] = mapped_column(Float, nullable=False)
    co2_level: Mapped[float] = mapped_column(Float, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), nullable=False
    )

    building: Mapped["Building"] = relationship(
        "Building", back_populates="air_quality_readings"
    )
