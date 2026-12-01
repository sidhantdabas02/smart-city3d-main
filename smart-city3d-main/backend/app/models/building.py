from sqlalchemy import BigInteger, Boolean, Column, Float, Integer, String
from app.database import Base
from sqlalchemy.orm import relationship


class Building(Base):
    """A real Faridabad building or POI, imported from OpenStreetMap.

    NULLABILITY IS DELIBERATE. OpenStreetMap is a volunteer dataset and is
    genuinely incomplete: of the 491 curated buildings only 23 record
    `building:levels` and only 136 have a traced footprint. `floors`, `area`
    and `address` are therefore nullable, and NULL means "OSM does not know",
    never zero. Nothing downstream may substitute a number for a NULL and then
    present it as data — the 3D scene uses a presentation-only fallback height
    for unknown floors, and that fallback is never written back here.

    `area` holds building FOOTPRINT area only. Campus and site outlines (a
    242,296 m2 hospital site, for instance) were deliberately kept out of this
    column during curation, because energy intensity is computed as
    consumption / area and a campus polygon would understate it by orders of
    magnitude.
    """

    __tablename__ = "buildings"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    # Present for 256 of 491 records; NULL when OSM has no addr:* tags.
    address = Column(String(255), nullable=True)
    building_type = Column(String(50), nullable=False)
    # From OSM `building:levels` when present (23 records), else NULL. Never estimated.
    floors = Column(Integer, nullable=True)
    # Geometry-derived footprint in m2 (136 records), else NULL. Never estimated.
    area = Column(Float, nullable=True)
    area_is_estimated = Column(Boolean, nullable=False, default=False)
    floors_are_estimated = Column(Boolean, nullable=False, default=False)

    # Real WGS84 coordinates, so the 3D scene can place buildings
    # geographically instead of on an arbitrary index grid.
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)

    # Provenance. BigInteger is required, not stylistic: 229 of the 491 OSM ids
    # exceed the 2^31 signed-int limit (the largest is 14048290237).
    osm_id = Column(BigInteger, nullable=True, unique=True, index=True)
    osm_type = Column(String(10), nullable=True)
    energy_readings = relationship(
        "EnergyReading",
        back_populates="building",
        cascade="all, delete-orphan",
    )
    traffic_readings = relationship(
        "TrafficReading",
        back_populates="building",
        cascade="all, delete-orphan",
    )
    air_quality_readings = relationship(
        "AirQuality",
        back_populates="building",
        cascade="all, delete-orphan",
    )
    # No delete-orphan: Alert.building_id is nullable (an alert may be
    # city-wide), so deleting a Building must not force-delete its alerts.
    alerts = relationship(
        "Alert",
        back_populates="building",
    )
    predictions = relationship(
        "Prediction",
        back_populates="building",
        cascade="all, delete-orphan",
    )