from datetime import datetime

from sqlalchemy import Float, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.database import Base


class TrafficReading(Base):
    __tablename__ = "traffic_readings"
    __table_args__ = (
        Index(
            "ix_traffic_readings_building_id_timestamp",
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
    vehicle_count: Mapped[int] = mapped_column(nullable=False)
    average_speed: Mapped[float] = mapped_column(Float, nullable=False)
    congestion_level: Mapped[str] = mapped_column(String(20), nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), nullable=False
    )

    building: Mapped["Building"] = relationship(
        "Building", back_populates="traffic_readings"
    )
