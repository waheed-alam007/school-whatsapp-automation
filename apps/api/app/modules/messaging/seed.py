from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.models.school import School
from app.modules.messaging.models import MessageTemplate
from app.modules.messaging.policy import TEMPLATE_INTENTS

DEFAULT_LANGUAGE = "en"


def seed_approved_templates(
    session: Session, *, school_id: uuid.UUID | None = None, school_slug: str | None = None
) -> list[MessageTemplate]:
    school = _resolve_school(session, school_id=school_id, school_slug=school_slug)
    created: list[MessageTemplate] = []
    now = utcnow()
    for intent in sorted(TEMPLATE_INTENTS):
        existing = session.scalar(
            select(MessageTemplate).where(
                MessageTemplate.school_id == school.id,
                MessageTemplate.intent == intent,
                MessageTemplate.language == DEFAULT_LANGUAGE,
            )
        )
        if existing is not None:
            created.append(existing)
            continue
        row = MessageTemplate(
            id=uuid.uuid4(),
            school_id=school.id,
            intent=intent,
            wa_template_name=f"{intent}_v1",
            language=DEFAULT_LANGUAGE,
            status="approved",
            created_at=now,
            updated_at=now,
        )
        session.add(row)
        created.append(row)
    session.commit()
    return created


def _resolve_school(
    session: Session, *, school_id: uuid.UUID | None, school_slug: str | None
) -> School:
    if school_id is not None:
        school = session.get(School, school_id)
    elif school_slug:
        school = session.scalar(select(School).where(School.slug == school_slug))
    else:
        raise ValueError("school_id or school_slug is required")
    if school is None:
        raise ValueError("school not found")
    return school
