"""Import ORM models so Alembic can see metadata.

Milestone 1 registers only the schools table. Later milestones import tenant models here.
"""

from app.core.db import Base

# Tenant root. No school_id: this table is the tenant.
from app.models.school import School  # noqa: F401

target_metadata = Base.metadata
