from typing import Optional

from pydantic import BaseModel, Field

from .common import ORMBase


class BuildingBase(BaseModel):
    """Shared building fields.

    `floors`, `area` and `address` are Optional because OpenStreetMap genuinely
    does not know them for most records. They are NOT defaulted to 0 or to a
    placeholder: a NULL travels all the way to the client so the UI can render
    "Unknown" rather than a number nobody measured.
    """

    name: str = Field(..., min_length=1, max_length=100)
    address: Optional[str] = Field(None, max_length=255)
    building_type: str = Field(..., min_length=1, max_length=50)
    floors: Optional[int] = Field(None, ge=1)
    area: Optional[float] = Field(None, gt=0)
    latitude: Optional[float] = Field(None, ge=-90, le=90)
    longitude: Optional[float] = Field(None, ge=-180, le=180)


class BuildingCreate(BuildingBase):
    osm_id: Optional[int] = None
    osm_type: Optional[str] = Field(None, max_length=10)


class BuildingUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    address: Optional[str] = Field(None, max_length=255)
    building_type: Optional[str] = Field(None, min_length=1, max_length=50)
    floors: Optional[int] = Field(None, ge=1)
    area: Optional[float] = Field(None, gt=0)
    latitude: Optional[float] = Field(None, ge=-90, le=90)
    longitude: Optional[float] = Field(None, ge=-180, le=180)


class BuildingResponse(BuildingBase, ORMBase):
    area_is_estimated: bool
    floors_are_estimated: bool
    id: int
    osm_id: Optional[int] = None
    osm_type: Optional[str] = None
