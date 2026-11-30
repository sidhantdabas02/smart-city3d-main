from app.schemas import EnergyReadingCreate, EnergyReadingResponse, EnergyReadingUpdate
from app.services import EnergyReadingService

from .base_router import create_crud_router

router = create_crud_router(
    service_cls=EnergyReadingService,
    create_schema=EnergyReadingCreate,
    update_schema=EnergyReadingUpdate,
    response_schema=EnergyReadingResponse,
    prefix="/energy-readings",
    tag="Energy Readings",
    entity_name="energy reading",
)
