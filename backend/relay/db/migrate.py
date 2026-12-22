"""Apply Alembic migrations from inside the application.

Used on serverless platforms (Vercel), where there is no separate release
step. A transaction-scoped advisory lock serialises concurrent cold starts:
the first instance migrates, the others wait, then find the schema at head.
The lock is transaction-scoped, so it also works through transaction-mode
connection poolers.
"""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, pool, text

BACKEND = Path(__file__).resolve().parents[2]
LOCK_ID = 0x52454C4159  # "RELAY"


def alembic_config() -> Config:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    cfg.attributes["skip_logging_config"] = True
    return cfg


def head_revision() -> str | None:
    return ScriptDirectory.from_config(alembic_config()).get_current_head()


def current_revision(connection) -> str | None:
    return MigrationContext.configure(connection).get_current_revision()


def upgrade_to_head(database_url: str) -> str | None:
    """Bring the schema to head. Returns the resulting revision."""
    engine = create_engine(
        database_url, poolclass=pool.NullPool, connect_args={"prepare_threshold": None, "connect_timeout": 15}
    )
    try:
        head = head_revision()
        with engine.connect() as probe:
            if current_revision(probe) == head:
                return head
        with engine.begin() as connection:
            connection.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": LOCK_ID})
            if current_revision(connection) != head:
                cfg = alembic_config()
                cfg.attributes["connection"] = connection
                command.upgrade(cfg, "head")
            return current_revision(connection)
    finally:
        engine.dispose()
