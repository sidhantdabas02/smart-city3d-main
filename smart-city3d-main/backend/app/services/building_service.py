from app.models import Building
from app.schemas import BuildingCreate, BuildingResponse, BuildingUpdate

from .base_service import BaseService


class BuildingService(BaseService[Building, BuildingCreate, BuildingUpdate, BuildingResponse]):
    model = Building
    response_schema = BuildingResponse
