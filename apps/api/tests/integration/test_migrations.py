from alembic import command
from alembic.config import Config
from app.core.config import get_settings
from app.core.db import engine
from sqlalchemy import inspect, text


def test_messaging_migration_upgrade_and_downgrade() -> None:
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", get_settings().database_url)
    try:
        command.downgrade(config, "0001_create_schools")
        engine.dispose()
        tables = set(inspect(engine).get_table_names())
        assert "schools" in tables
        assert "outbound_messages" not in tables
        command.upgrade(config, "0002_create_messaging_tables")
        engine.dispose()
        tables = set(inspect(engine).get_table_names())
        assert {
            "wa_contacts",
            "message_templates",
            "outbound_messages",
            "inbound_messages",
            "webhook_events",
        }.issubset(tables)
        with engine.connect() as connection:
            version = connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
        assert version == "0002_create_messaging_tables"
    finally:
        command.upgrade(config, "head")
        engine.dispose()
