from typing import List, Optional, Sequence, Type

from fastapi import APIRouter, Depends, params, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.services.base_service import BaseService


def create_crud_router(
    *,
    service_cls: Type[BaseService],
    create_schema: Type[BaseModel],
    update_schema: Type[BaseModel],
    response_schema: Type[BaseModel],
    prefix: str,
    tag: str,
    entity_name: str,
    write_dependencies: Optional[Sequence[params.Depends]] = None,
    delete_dependencies: Optional[Sequence[params.Depends]] = None,
) -> APIRouter:
    """Build a full CRUD APIRouter for one entity.

    Every entity needs the identical 5-endpoint shape (create/list/get/
    update/delete), so it's generated once here instead of retyping the
    same route bodies in 6 files — mirrors how BaseService centralizes
    the CRUD logic itself. Each router call is pure wiring: no business
    logic lives here or in the resulting endpoints, only Depends(get_db)
    and a call into the service.

    `write_dependencies` (applied to POST/PATCH) and `delete_dependencies`
    (applied to DELETE) let a caller require authentication or a role on the
    mutating routes only. Both default to empty, so routers that do not pass
    them keep exactly the behaviour they had before auth existed. Reads are
    left open here; callers opt in to protecting them.
    """

    write_deps = list(write_dependencies or [])
    delete_deps = list(delete_dependencies or [])

    router = APIRouter(prefix=prefix, tags=[tag])

    @router.post(
        "",
        response_model=response_schema,
        status_code=status.HTTP_201_CREATED,
        dependencies=write_deps,
        summary=f"Create a {entity_name}",
        description=f"Create a new {entity_name} record.",
    )
    def create(payload: create_schema, db: Session = Depends(get_db)):
        return service_cls(db).create(payload)

    @router.get(
        "",
        response_model=List[response_schema],
        status_code=status.HTTP_200_OK,
        summary=f"List {entity_name}s",
        description=f"List {entity_name} records, paginated with skip/limit.",
    )
    def list_all(skip: int = 0, limit: int = 100, db: Session = Depends(get_db)):
        return service_cls(db).get_all(skip=skip, limit=limit)

    @router.get(
        "/{record_id}",
        response_model=response_schema,
        status_code=status.HTTP_200_OK,
        summary=f"Get a {entity_name} by ID",
        description=f"Fetch a single {entity_name} by its ID, or 404 if it doesn't exist.",
    )
    def get_one(record_id: int, db: Session = Depends(get_db)):
        return service_cls(db).get_by_id(record_id)

    @router.patch(
        "/{record_id}",
        response_model=response_schema,
        status_code=status.HTTP_200_OK,
        dependencies=write_deps,
        summary=f"Update a {entity_name}",
        description=f"Partially update a {entity_name} — only send the fields you want to change.",
    )
    def update(record_id: int, payload: update_schema, db: Session = Depends(get_db)):
        return service_cls(db).update(record_id, payload)

    @router.delete(
        "/{record_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        dependencies=delete_deps,
        summary=f"Delete a {entity_name}",
        description=f"Delete a {entity_name} by its ID.",
    )
    def delete(record_id: int, db: Session = Depends(get_db)):
        service_cls(db).delete(record_id)

    return router
