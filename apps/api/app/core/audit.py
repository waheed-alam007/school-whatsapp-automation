from __future__ import annotations

import ipaddress
import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.modules.auth.models import AuditLog

FORBIDDEN_METADATA_KEYS = {
    "password",
    "password_hash",
    "token",
    "access_token",
    "refresh_token",
    "secret",
    "body",
    "message_body",
}


def sanitize_metadata(metadata: dict[str, Any] | None) -> dict[str, Any]:
    clean: dict[str, Any] = {}
    for key, value in (metadata or {}).items():
        lowered = key.lower()
        if lowered in FORBIDDEN_METADATA_KEYS or "password" in lowered or "token" in lowered:
            continue
        if isinstance(value, str) and len(value) > 200:
            continue
        clean[key] = value
    return clean


def normalize_ip(ip: str | None) -> str | None:
    if not ip:
        return None
    try:
        return str(ipaddress.ip_address(ip))
    except ValueError:
        return None


def insert_audit(
    session: Session,
    *,
    school_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    action: str,
    entity_type: str,
    entity_id: uuid.UUID,
    metadata: dict[str, Any] | None = None,
    ip: str | None = None,
    request_id: str | None = None,
) -> AuditLog:
    row = AuditLog(
        school_id=school_id,
        actor_user_id=actor_user_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        metadata_=sanitize_metadata(metadata),
        ip=normalize_ip(ip),
        request_id=request_id,
        created_at=utcnow(),
    )
    session.add(row)
    return row
