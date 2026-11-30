from app.models import EnergyReading
from app.schemas import EnergyReadingCreate, EnergyReadingResponse, EnergyReadingUpdate

from .base_service import BaseService


class EnergyReadingService(
    BaseService[EnergyReading, EnergyReadingCreate, EnergyReadingUpdate, EnergyReadingResponse]
):
    model = EnergyReading
    response_schema = EnergyReadingResponse
