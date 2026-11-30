from typing import Generic, List, Type, TypeVar

from fastapi import HTTPException, status
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import Base

ModelType = TypeVar("ModelType", bound=Base)
CreateSchemaType = TypeVar("CreateSchemaType", bound=BaseModel)
UpdateSchemaType = TypeVar("UpdateSchemaType", bound=BaseModel)
ResponseSchemaType = TypeVar("ResponseSchemaType", bound=BaseModel)


class BaseService(Generic[ModelType, CreateSchemaType, UpdateSchemaType, ResponseSchemaType]):
    """Generic CRUD service. Concrete services only declare `model` and
    `response_schema` — create/get/update/delete and their error handling
    are written once here instead of six times.

    Responses are converted to their Pydantic schema before returning,
    while `self.db` is still open. Returning bare ORM instances instead
    would risk a DetachedInstanceError the moment a caller touches an
    attribute after the request's session has been closed by `get_db`.
    """

    model: Type[ModelType]
    response_schema: Type[ResponseSchemaType]

    def __init__(self, db: Session):
        self.db = db

    def _to_response(self, obj: ModelType) -> ResponseSchemaType:
        return self.response_schema.model_validate(obj)

    def _get_or_404(self, record_id: int) -> ModelType:
        obj = self.db.get(self.model, record_id)
        if obj is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"{self.model.__name__} with id={record_id} not found",
            )
        return obj

    def _commit(self) -> None:
        try:
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid or conflicting data for {self.model.__name__}.",
            ) from exc
        except SQLAlchemyError as exc:
            self.db.rollback()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Database error while saving {self.model.__name__}.",
            ) from exc

    def create(self, data: CreateSchemaType) -> ResponseSchemaType:
        obj = self.model(**data.model_dump())
        self.db.add(obj)
        self._commit()
        self.db.refresh(obj)
        return self._to_response(obj)

    def get_by_id(self, record_id: int) -> ResponseSchemaType:
        return self._to_response(self._get_or_404(record_id))

    def get_all(self, skip: int = 0, limit: int = 100) -> List[ResponseSchemaType]:
        limit = min(limit, 500)  # guard against accidental unbounded scans
        objs = (
            self.db.query(self.model)
            .order_by(self.model.id)
            .offset(skip)
            .limit(limit)
            .all()
        )
        return [self._to_response(o) for o in objs]

    def update(self, record_id: int, data: UpdateSchemaType) -> ResponseSchemaType:
        obj = self._get_or_404(record_id)
        update_data = data.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(obj, field, value)
        self._commit()
        self.db.refresh(obj)
        return self._to_response(obj)

    def delete(self, record_id: int) -> None:
        obj = self._get_or_404(record_id)
        self.db.delete(obj)
        self._commit()
