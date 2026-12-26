"""Database engine and session factory.

Server-side prepared statements are disabled so the same code works through
transaction-mode connection poolers (Neon's pooled endpoint, PgBouncer), which
serverless deployments rely on.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker


def make_session_factory(database_url: str, *, serverless: bool = False) -> sessionmaker:
    engine = create_engine(
        database_url,
        pool_pre_ping=True,
        hide_parameters=True,  # an error never quotes the values of a row
        pool_size=3 if serverless else 10,
        max_overflow=7 if serverless else 10,
        pool_recycle=300 if serverless else -1,
        connect_args={"prepare_threshold": None, "connect_timeout": 15},
    )
    return sessionmaker(bind=engine, expire_on_commit=False)


@contextmanager
def snapshot(sf: sessionmaker) -> Iterator[Session]:
    """A read of one instant: what several queries return belongs together."""
    with sf() as session:
        session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
        yield session
