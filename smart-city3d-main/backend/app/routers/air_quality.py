from app.schemas import AirQualityCreate, AirQualityResponse, AirQualityUpdate
from app.services import AirQualityService

from .base_router import create_crud_router

router = create_crud_router(
    service_cls=AirQualityService,
    create_schema=AirQualityCreate,
    update_schema=AirQualityUpdate,
    response_schema=AirQualityResponse,
    prefix="/air-quality",
    tag="Air Quality",
    entity_name="air quality reading",
)
