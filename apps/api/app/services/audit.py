import uuid
from datetime import date, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditLog
from app.models.base import utcnow


def jsonable(v):
    if isinstance(v, uuid.UUID):
        return str(v)
    if isinstance(v, date | datetime):
        return v.isoformat()
    if isinstance(v, dict):
        return {k: jsonable(x) for k, x in v.items()}
    if isinstance(v, list | tuple | set):
        return [jsonable(x) for x in v]
    return v


def audit(
    db: AsyncSession,
    action: str,
    *,
    actor_id: uuid.UUID | None = None,
    target_type: str | None = None,
    target_id: object | None = None,
    ip: str | None = None,
    **data,
) -> None:
    """Adds an audit row to the current transaction, so it commits together with the change it records."""
    db.add(
        AuditLog(
            action=action,
            actor_id=actor_id,
            target_type=target_type,
            target_id=str(target_id) if target_id is not None else None,
            data=jsonable(data),
            ip=ip,
            created_at=utcnow(),
        )
    )
