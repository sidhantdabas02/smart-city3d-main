from app.models import Prediction
from app.schemas import PredictionCreate, PredictionResponse, PredictionUpdate

from .base_service import BaseService


class PredictionService(
    BaseService[Prediction, PredictionCreate, PredictionUpdate, PredictionResponse]
):
    model = Prediction
    response_schema = PredictionResponse
