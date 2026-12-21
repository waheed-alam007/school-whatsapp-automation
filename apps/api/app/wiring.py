"""Composition root.

This is the only place that will connect messaging events to admissions.
Milestone 2 registers the WhatsApp webhook. Admissions subscribers come later.
"""

from fastapi import FastAPI

from app.modules.auth.audit_router import router as audit_router
from app.modules.auth.router import router as auth_router
from app.modules.auth.users_router import router as users_router
from app.modules.messaging.router import router as messaging_router
from app.modules.messaging.staff_router import messages_router, templates_router
from app.modules.students.academics_router import (
    assignments_router,
    sections_router,
    subjects_router,
)
from app.modules.students.router import guardians_router, students_router


def configure(app: FastAPI | None = None) -> None:
    if app is not None:
        app.include_router(auth_router)
        app.include_router(users_router)
        app.include_router(audit_router)
        app.include_router(messaging_router)
        app.include_router(templates_router)
        app.include_router(messages_router)
        app.include_router(students_router)
        app.include_router(guardians_router)
        app.include_router(sections_router)
        app.include_router(subjects_router)
        app.include_router(assignments_router)
