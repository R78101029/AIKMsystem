"""PostgreSQL 16 + pgvector connection helper."""

from __future__ import annotations

import os
from contextlib import contextmanager
from typing import Iterator

import psycopg
from psycopg.rows import dict_row


def build_dsn_from_env() -> str:
    """Build PostgreSQL DSN from DATABASE_URL or POSTGRES_* environment variables."""
    if url := os.getenv("DATABASE_URL"):
        return url
    user = os.getenv("POSTGRES_USER", "km")
    password = os.getenv("POSTGRES_PASSWORD", "km_dev_only")
    host = os.getenv("POSTGRES_HOST", "127.0.0.1")
    port = os.getenv("POSTGRES_PORT", "5432")
    dbname = os.getenv("POSTGRES_DB", "km")
    return f"postgresql://{user}:{password}@{host}:{port}/{dbname}"


@contextmanager
def get_connection(dsn: str | None = None) -> Iterator[psycopg.Connection]:
    """Open a psycopg connection configured with search_path = km, public."""
    conn = psycopg.connect(
        dsn or build_dsn_from_env(),
        row_factory=dict_row,
        options="-c search_path=km,public",
    )
    try:
        yield conn
    finally:
        conn.close()
