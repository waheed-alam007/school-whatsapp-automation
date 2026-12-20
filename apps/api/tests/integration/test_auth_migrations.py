from uuid import uuid4

from alembic import command
from alembic.config import Config
from app.core.config import get_settings
from app.core.db import engine
from sqlalchemy import inspect, text
from sqlalchemy.exc import DBAPIError, IntegrityError


def _alembic_config() -> Config:
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", get_settings().database_url)
    return config


def test_auth_migration_upgrade_creates_section_9_3_tables() -> None:
    config = _alembic_config()
    try:
        command.downgrade(config, "0003_create_auth_audit_tables")
        engine.dispose()
        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
        assert {"users", "refresh_tokens", "audit_logs"}.issubset(tables)

        user_columns = {column["name"] for column in inspector.get_columns("users")}
        assert user_columns == {
            "id",
            "school_id",
            "email",
            "password_hash",
            "full_name",
            "role",
            "is_active",
            "staff_phone_e164",
            "alert_on_admission",
            "created_at",
            "updated_at",
        }
        refresh_columns = {column["name"] for column in inspector.get_columns("refresh_tokens")}
        assert refresh_columns == {
            "id",
            "school_id",
            "user_id",
            "token_hash",
            "expires_at",
            "revoked_at",
            "created_at",
        }
        audit_columns = {column["name"] for column in inspector.get_columns("audit_logs")}
        assert audit_columns == {
            "id",
            "school_id",
            "actor_user_id",
            "action",
            "entity_type",
            "entity_id",
            "metadata",
            "ip",
            "request_id",
            "created_at",
        }

        user_uniques = {
            constraint["name"] for constraint in inspector.get_unique_constraints("users")
        }
        assert "uq_users_email" in user_uniques
        assert "uq_users_school_id_id" in user_uniques
        refresh_uniques = {
            constraint["name"] for constraint in inspector.get_unique_constraints("refresh_tokens")
        }
        assert "uq_refresh_tokens_token_hash" in refresh_uniques

        user_indexes = {index["name"] for index in inspector.get_indexes("users")}
        assert "ix_users_school_id_role" in user_indexes
        assert "ix_users_school_alert_on_admission" in user_indexes
        refresh_indexes = {index["name"] for index in inspector.get_indexes("refresh_tokens")}
        assert "ix_refresh_tokens_school_user_expires" in refresh_indexes
        audit_indexes = {index["name"] for index in inspector.get_indexes("audit_logs")}
        assert "ix_audit_logs_school_created_at" in audit_indexes
        assert "ix_audit_logs_school_entity" in audit_indexes

        with engine.connect() as connection:
            email_type = connection.execute(
                text(
                    """
                    SELECT data_type
                    FROM information_schema.columns
                    WHERE table_name = 'users' AND column_name = 'email'
                    """
                )
            ).scalar()
            version = connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
        assert email_type == "USER-DEFINED"
        assert version == "0003_create_auth_audit_tables"
    finally:
        command.upgrade(config, "head")
        engine.dispose()


def test_refresh_tokens_reject_user_from_another_school() -> None:
    school_a = uuid4()
    school_b = uuid4()
    user_a = uuid4()
    token_id = uuid4()
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                INSERT INTO schools (id, name, slug, timezone, status)
                VALUES
                    (:school_a, 'School A', :slug_a, 'Asia/Karachi', 'active'),
                    (:school_b, 'School B', :slug_b, 'Asia/Karachi', 'active')
                """
            ),
            {
                "school_a": school_a,
                "school_b": school_b,
                "slug_a": f"a-{school_a.hex[:10]}",
                "slug_b": f"b-{school_b.hex[:10]}",
            },
        )
        connection.execute(
            text(
                """
                INSERT INTO users (
                    id, school_id, email, password_hash, full_name, role
                ) VALUES (
                    :user_a, :school_a, :email, 'hash', 'Admin A', 'admin'
                )
                """
            ),
            {
                "user_a": user_a,
                "school_a": school_a,
                "email": f"admin-{user_a.hex[:8]}@example.test",
            },
        )
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT INTO refresh_tokens (
                        id, school_id, user_id, token_hash, expires_at
                    ) VALUES (
                        :token_id, :school_b, :user_a, :token_hash, now() + interval '14 days'
                    )
                    """
                ),
                {
                    "token_id": token_id,
                    "school_b": school_b,
                    "user_a": user_a,
                    "token_hash": f"hash-{token_id.hex}",
                },
            )
        raise AssertionError("cross-school refresh token insert should fail")
    except (IntegrityError, DBAPIError):
        pass
    finally:
        with engine.begin() as connection:
            connection.execute(
                text("DELETE FROM refresh_tokens WHERE user_id = :user_a"), {"user_a": user_a}
            )
            connection.execute(text("DELETE FROM users WHERE id = :user_a"), {"user_a": user_a})
            connection.execute(
                text("DELETE FROM schools WHERE id IN (:school_a, :school_b)"),
                {"school_a": school_a, "school_b": school_b},
            )


def test_auth_migration_downgrade_leaves_m2_tables() -> None:
    config = _alembic_config()
    try:
        command.downgrade(config, "0002_create_messaging_tables")
        engine.dispose()
        tables = set(inspect(engine).get_table_names())
        assert "users" not in tables
        assert "refresh_tokens" not in tables
        assert "audit_logs" not in tables
        assert {
            "schools",
            "wa_contacts",
            "message_templates",
            "outbound_messages",
            "inbound_messages",
            "webhook_events",
        }.issubset(tables)
    finally:
        command.upgrade(config, "head")
        engine.dispose()


def test_application_role_can_insert_and_select_audit_logs_only() -> None:
    school_id = uuid4()
    entity_id = uuid4()
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                INSERT INTO schools (id, name, slug, timezone, status)
                VALUES (:school_id, 'Audit School', :slug, 'Asia/Karachi', 'active')
                """
            ),
            {"school_id": school_id, "slug": f"audit-{school_id.hex[:10]}"},
        )
    try:
        with engine.connect() as connection:
            connection.execute(text("SET ROLE school_app"))
            connection.execute(
                text(
                    """
                    INSERT INTO audit_logs (
                        school_id, action, entity_type, entity_id, metadata
                    ) VALUES (
                        :school_id, 'test.insert', 'school', :entity_id, '{}'::jsonb
                    )
                    """
                ),
                {"school_id": school_id, "entity_id": entity_id},
            )
            count = connection.execute(
                text("SELECT count(*) FROM audit_logs WHERE school_id = :school_id"),
                {"school_id": school_id},
            ).scalar()
            assert count == 1
            connection.commit()

        with engine.connect() as connection:
            connection.execute(text("SET ROLE school_app"))
            try:
                connection.execute(
                    text("UPDATE audit_logs SET action = 'mutated' WHERE school_id = :school_id"),
                    {"school_id": school_id},
                )
                connection.commit()
                raise AssertionError("application role must not update audit_logs")
            except DBAPIError:
                connection.rollback()

        with engine.connect() as connection:
            connection.execute(text("SET ROLE school_app"))
            try:
                connection.execute(
                    text("DELETE FROM audit_logs WHERE school_id = :school_id"),
                    {"school_id": school_id},
                )
                connection.commit()
                raise AssertionError("application role must not delete audit_logs")
            except DBAPIError:
                connection.rollback()
    finally:
        with engine.begin() as connection:
            connection.execute(text("RESET ROLE"))
            connection.execute(
                text("DELETE FROM audit_logs WHERE school_id = :school_id"),
                {"school_id": school_id},
            )
            connection.execute(
                text("DELETE FROM schools WHERE id = :school_id"), {"school_id": school_id}
            )
