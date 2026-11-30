from app.models import Alert
from app.schemas import AlertCreate, AlertResponse, AlertUpdate

from .base_service import BaseService


class AlertService(BaseService[Alert, AlertCreate, AlertUpdate, AlertResponse]):
    model = Alert
    response_schema = AlertResponse
