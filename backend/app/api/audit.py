import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.db.session import get_db
from app.models.audit_log import AuditActorType
from app.models.user import User
from app.schemas.audit import AuditLogResponse
from app.schemas.common import PaginatedResponse
from app.services import audit_service

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("", response_model=PaginatedResponse[AuditLogResponse])
def list_audit_events(
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    run_id: Annotated[uuid.UUID | None, Query()] = None,
    event: Annotated[str | None, Query(max_length=64)] = None,
    actor_type: Annotated[AuditActorType | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PaginatedResponse[AuditLogResponse]:
    """List append-only audit events across all runs (admin only)."""
    items, total = audit_service.list_all_audit(
        db,
        run_id=run_id,
        event=event,
        actor_type=actor_type,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse(
        items=[AuditLogResponse.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )
