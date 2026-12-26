"""SQLAlchemy 2.x synchronous engine, session factory, and health probe."""

from collections.abc import Generator
from typing import Literal

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


def _build_engine(database_url: str) -> Engine:
    connect_args: dict[str, object] = {}
    if database_url.startswith("postgresql"):
        # Fail fast instead of hanging health checks or startup probes when DB is down.
        connect_args["connect_timeout"] = 3
    elif database_url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
    return create_engine(
        database_url,
        pool_pre_ping=True,
        connect_args=connect_args,
    )


settings = get_settings()
engine = _build_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, class_=Session)


def get_db() -> Generator[Session, None, None]:
    """Yield a scoped SQLAlchemy session and ensure cleanup."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_database_connection(
    target_engine: Engine | None = None,
) -> Literal["connected", "unavailable"]:
    """Run a lightweight read-only SELECT 1 probe and return honest connectivity status."""
    probe_engine = target_engine or engine
    try:
        with probe_engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return "connected"
    except (SQLAlchemyError, OSError):
        return "unavailable"
