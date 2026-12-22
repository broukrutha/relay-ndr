"""Apply Alembic migrations from inside the application.

Used on serverless platforms (Vercel), where there is no separate release
step. A transaction-scoped advisory lock serialises concurrent cold starts:
the first instance migrates, the others wait, then find the schema at head.
The lock is transaction-scoped, so it also works through transaction-mode
connection poolers.

A database can be newer than the code: after an instant rollback, the older
build starts against the schema the newer build applied. Migrations here only
add (new tables, nullable columns, indexes), so the older build leaves such a
schema alone and serves, instead of failing on a revision it does not know.
"""

from __future__ import annotations

import logging
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, pool, text

BACKEND = Path(__file__).resolve().parents[2]
LOCK_ID = 0x52454C4159  # "RELAY"
log = logging.getLogger("relay.migrate")


def alembic_config() -> Config:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    cfg.attributes["skip_logging_config"] = True
    return cfg


def head_revision() -> str | None:
    return ScriptDirectory.from_config(alembic_config()).get_current_head()


def current_revision(connection) -> str | None:
    return MigrationContext.configure(connection).get_current_revision()


def newer_than_this_build(revision: str | None) -> bool:
    """True for a revision applied by a newer build (this one cannot name it)."""
    if revision is None:
        return False
    known = {script.revision for script in ScriptDirectory.from_config(alembic_config()).walk_revisions()}
    return revision not in known


def upgrade_to_head(database_url: str) -> str | None:
    """Bring the schema to head (never backwards). Returns the resulting revision."""
    engine = create_engine(
        database_url, poolclass=pool.NullPool, connect_args={"prepare_threshold": None, "connect_timeout": 15}
    )
    try:
        head = head_revision()
        with engine.connect() as probe:
            current = current_revision(probe)
            if current == head:
                return head
            if newer_than_this_build(current):
                log.warning("schema %s is newer than this build (%s): serving without migrating", current, head)
                return current
        with engine.begin() as connection:
            connection.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": LOCK_ID})
            current = current_revision(connection)
            if current != head and not newer_than_this_build(current):
                cfg = alembic_config()
                cfg.attributes["connection"] = connection
                command.upgrade(cfg, "head")
            return current_revision(connection)
    finally:
        engine.dispose()
