"""create users, refresh tokens, and audit logs

Revision ID: 0003_create_auth_audit_tables
Revises: 0002_create_messaging_tables
Create Date: 2026-12-19

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_create_auth_audit_tables"
down_revision: Union[str, Sequence[str], None] = "0002_create_messaging_tables"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

APP_ROLE = "school_app"


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS citext")

    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("school_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("email", postgresql.CITEXT(), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("full_name", sa.Text(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("staff_phone_e164", sa.Text(), nullable=True),
        sa.Column(
            "alert_on_admission", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint("role IN ('admin', 'teacher', 'accountant')", name="ck_users_role"),
        sa.ForeignKeyConstraint(
            ["school_id"],
            ["schools.id"],
            name="fk_users_school_id",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("email", name="uq_users_email"),
        sa.UniqueConstraint("school_id", "id", name="uq_users_school_id_id"),
    )
    op.create_index("ix_users_school_id_role", "users", ["school_id", "role"], unique=False)
    op.create_index(
        "ix_users_school_alert_on_admission",
        "users",
        ["school_id", "alert_on_admission"],
        unique=False,
        postgresql_where=sa.text("alert_on_admission IS TRUE AND is_active IS TRUE"),
    )

    op.create_table(
        "refresh_tokens",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("school_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["school_id"],
            ["schools.id"],
            name="fk_refresh_tokens_school_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["school_id", "user_id"],
            ["users.school_id", "users.id"],
            name="fk_refresh_tokens_school_user",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("token_hash", name="uq_refresh_tokens_token_hash"),
    )
    op.create_index(
        "ix_refresh_tokens_school_user_expires",
        "refresh_tokens",
        ["school_id", "user_id", "expires_at"],
        unique=False,
    )

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True, nullable=False),
        sa.Column("school_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("actor_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("entity_type", sa.Text(), nullable=False),
        sa.Column("entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("ip", postgresql.INET(), nullable=True),
        sa.Column("request_id", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["school_id"],
            ["schools.id"],
            name="fk_audit_logs_school_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["school_id", "actor_user_id"],
            ["users.school_id", "users.id"],
            name="fk_audit_logs_school_actor",
            ondelete="RESTRICT",
        ),
    )
    op.create_index(
        "ix_audit_logs_school_created_at",
        "audit_logs",
        ["school_id", sa.text("created_at DESC")],
        unique=False,
    )
    op.create_index(
        "ix_audit_logs_school_entity",
        "audit_logs",
        ["school_id", "entity_type", "entity_id"],
        unique=False,
    )

    _grant_audit_privileges()


def downgrade() -> None:
    op.execute(f"REVOKE ALL ON TABLE audit_logs FROM {APP_ROLE}")
    op.drop_index("ix_audit_logs_school_entity", table_name="audit_logs")
    op.drop_index("ix_audit_logs_school_created_at", table_name="audit_logs")
    op.drop_table("audit_logs")
    op.drop_index("ix_refresh_tokens_school_user_expires", table_name="refresh_tokens")
    op.drop_table("refresh_tokens")
    op.drop_index("ix_users_school_alert_on_admission", table_name="users")
    op.drop_index("ix_users_school_id_role", table_name="users")
    op.drop_table("users")


def _grant_audit_privileges() -> None:
    """Application role may insert and select audit rows, and may not change them.

    Local Compose still connects as the bootstrap superuser until M10 creates
    separate production roles. This grant is what M3-T1 proves.
    """
    op.execute(
        f"""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
                CREATE ROLE {APP_ROLE} NOLOGIN;
            END IF;
        END
        $$;
        """
    )
    op.execute(f"GRANT USAGE ON SCHEMA public TO {APP_ROLE}")
    op.execute(f"GRANT SELECT, INSERT ON TABLE audit_logs TO {APP_ROLE}")
    op.execute(f"REVOKE UPDATE, DELETE, TRUNCATE ON TABLE audit_logs FROM {APP_ROLE}")
    op.execute(f"GRANT USAGE, SELECT ON SEQUENCE audit_logs_id_seq TO {APP_ROLE}")
