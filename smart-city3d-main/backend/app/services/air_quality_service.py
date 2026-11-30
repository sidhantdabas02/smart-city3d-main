from app.models import AirQuality
from app.schemas import AirQualityCreate, AirQualityResponse, AirQualityUpdate

from .base_service import BaseService


class AirQualityService(
    BaseService[AirQuality, AirQualityCreate, AirQualityUpdate, AirQualityResponse]
):
    model = AirQuality
    response_schema = AirQualityResponse
