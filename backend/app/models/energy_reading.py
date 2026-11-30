from sqlalchemy import Column, Integer, Float, DateTime, ForeignKey, Index
from sqlalchemy.orm import relationship
from datetime import datetime

from app.database import Base


class EnergyReading(Base):
    __tablename__ = "energy_readings"
    __table_args__ = (
        # Analytics filters on (building_id, timestamp) for per-building
        # trends, and on timestamp alone for city-wide dashboard queries.
        # The composite also serves building_id-only lookups via its
        # leftmost prefix, so no separate building_id index is needed.
        Index(
            "ix_energy_readings_building_id_timestamp",
            "building_id",
            "timestamp",
        ),
        Index("ix_energy_readings_timestamp", "timestamp"),
    )

    id = Column(Integer, primary_key=True, index=True)
    building_id = Column(Integer, ForeignKey("buildings.id"), nullable=False)

    timestamp = Column(DateTime, default=datetime.utcnow, nullable=False)
    energy_consumption = Column(Float, nullable=False)
    voltage = Column(Float, nullable=False)
    current = Column(Float, nullable=False)
    power_factor = Column(Float, nullable=False)

    building = relationship("Building", back_populates="energy_readings")