"""Import ORM models so Alembic can see metadata."""

from app.core.db import Base

# Tenant root. No school_id: this table is the tenant.
from app.models.school import School  # noqa: F401
from app.modules.auth.models import AuditLog, RefreshToken, User  # noqa: F401
from app.modules.messaging.models import (  # noqa: F401
    InboundMessage,
    MessageTemplate,
    OutboundMessage,
    WaContact,
    WebhookEvent,
)
from app.modules.students.models import (  # noqa: F401
    Enrollment,
    Guardian,
    Section,
    Student,
    Subject,
    TeacherAssignment,
)

target_metadata = Base.metadata
