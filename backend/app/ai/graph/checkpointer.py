"""PostgreSQL checkpointer helper for resumable LangGraph workflows (P7.1)."""

from __future__ import annotations

import hashlib
import threading
from collections.abc import Callable, Generator
from contextlib import AbstractContextManager, contextmanager
from typing import Any

from langgraph.checkpoint.postgres import PostgresSaver

_setup_lock = threading.Lock()
_initialized_keys: set[str] = set()

CheckpointerProvider = Callable[[], AbstractContextManager[Any]]


def normalize_psycopg_conninfo(database_url: str) -> str:
    """Convert SQLAlchemy PostgreSQL URLs to libpq/psycopg connection strings.

    Never log the returned string because it may contain database credentials.
    """
    if database_url.startswith("postgresql+psycopg://"):
        return "postgresql://" + database_url.removeprefix("postgresql+psycopg://")
    if database_url.startswith("postgresql+psycopg2://"):
        return "postgresql://" + database_url.removeprefix("postgresql+psycopg2://")
    if database_url.startswith("postgres://"):
        return "postgresql://" + database_url.removeprefix("postgres://")
    return database_url


def is_postgres_url(database_url: str) -> bool:
    """Return True when the URL targets PostgreSQL."""
    return database_url.startswith(("postgresql://", "postgresql+", "postgres://"))


def reset_setup_cache() -> None:
    """Clear the idempotent table-setup cache (intended for tests)."""
    with _setup_lock:
        _initialized_keys.clear()


@contextmanager
def open_postgres_checkpointer(
    database_url: str,
    *,
    auto_setup: bool = True,
) -> Generator[PostgresSaver, None, None]:
    """Open a PostgresSaver context backed by the configured PostgreSQL database."""
    if not is_postgres_url(database_url):
        raise RuntimeError(
            "PostgreSQL checkpointer requires a PostgreSQL DATABASE_URL "
            "(override checkpointer provider in offline tests)."
        )
    conninfo = normalize_psycopg_conninfo(database_url)
    key = hashlib.sha256(conninfo.encode("utf-8")).hexdigest()

    with PostgresSaver.from_conn_string(conninfo) as saver:
        if auto_setup:
            with _setup_lock:
                if key not in _initialized_keys:
                    saver.setup()
                    _initialized_keys.add(key)
        yield saver


def build_checkpointer_provider(database_url: str) -> CheckpointerProvider:
    """Create a reusable zero-arg context-manager factory for dependency injection."""

    def _provider() -> AbstractContextManager[Any]:
        return open_postgres_checkpointer(database_url)

    return _provider
