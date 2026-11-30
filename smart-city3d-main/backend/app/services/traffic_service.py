from app.models import TrafficReading
from app.schemas import TrafficReadingCreate, TrafficReadingResponse, TrafficReadingUpdate

from .base_service import BaseService


class TrafficReadingService(
    BaseService[TrafficReading, TrafficReadingCreate, TrafficReadingUpdate, TrafficReadingResponse]
):
    model = TrafficReading
    response_schema = TrafficReadingResponse
