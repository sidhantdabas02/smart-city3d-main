from app.schemas import TrafficReadingCreate, TrafficReadingResponse, TrafficReadingUpdate
from app.services import TrafficReadingService

from .base_router import create_crud_router

router = create_crud_router(
    service_cls=TrafficReadingService,
    create_schema=TrafficReadingCreate,
    update_schema=TrafficReadingUpdate,
    response_schema=TrafficReadingResponse,
    prefix="/traffic-readings",
    tag="Traffic Readings",
    entity_name="traffic reading",
)
