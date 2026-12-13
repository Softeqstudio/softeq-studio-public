"""Administrator activity history."""
from typing import Optional

from sqlalchemy.orm import Session

from .models import ActivityLog, AdminUser
from .utils import client_ip


def log_activity(
    db: Session,
    admin: Optional[AdminUser],
    action: str,
    entity_type: str,
    summary: str,
    entity_id: Optional[int] = None,
    request=None,
) -> None:
    """Queue an activity record. The caller commits it with its own changes."""
    db.add(
        ActivityLog(
            admin_id=admin.id if admin else None,
            admin_username=admin.username if admin else "system",
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            summary=summary[:300],
            ip=client_ip(request) if request is not None else "",
        )
    )
