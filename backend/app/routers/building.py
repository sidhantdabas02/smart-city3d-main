from fastapi import Depends

from app.schemas import BuildingCreate, BuildingResponse, BuildingUpdate
from app.services import BuildingService
from app.services.auth import get_current_active_user, require_role

from .base_router import create_crud_router

# Buildings are the demonstration surface for auth:
#   reads   -> open (dashboards and analytics consume them)
#   write   -> any authenticated, active user
#   delete  -> admin only (destructive, and cascades to every reading)
router = create_crud_router(
    service_cls=BuildingService,
    create_schema=BuildingCreate,
    update_schema=BuildingUpdate,
    response_schema=BuildingResponse,
    prefix="/buildings",
    tag="Buildings",
    entity_name="building",
    write_dependencies=[Depends(get_current_active_user)],
    delete_dependencies=[Depends(require_role("admin"))],
)
