from app.schemas import PredictionCreate, PredictionResponse, PredictionUpdate
from app.services import PredictionService

from .base_router import create_crud_router

router = create_crud_router(
    service_cls=PredictionService,
    create_schema=PredictionCreate,
    update_schema=PredictionUpdate,
    response_schema=PredictionResponse,
    prefix="/predictions",
    tag="Predictions",
    entity_name="prediction",
)
