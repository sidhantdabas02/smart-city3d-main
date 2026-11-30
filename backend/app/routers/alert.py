from app.schemas import AlertCreate, AlertResponse, AlertUpdate
from app.services import AlertService

from .base_router import create_crud_router

router = create_crud_router(
    service_cls=AlertService,
    create_schema=AlertCreate,
    update_schema=AlertUpdate,
    response_schema=AlertResponse,
    prefix="/alerts",
    tag="Alerts",
    entity_name="alert",
)
