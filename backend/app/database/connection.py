"""Database engine and connection helpers."""

import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

load_dotenv(Path(__file__).resolve().parents[2] / ".env")


def _database_url() -> str:
    # A local SQLite default keeps a fresh checkout runnable. Deployments should
    # set DATABASE_URL to the Neon PostgreSQL connection string.
    return os.getenv("DATABASE_URL", "sqlite:///./trafficwatch.db")


def create_database_engine() -> Engine:
    url = _database_url()
    kwargs = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    elif url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    return create_engine(url, **kwargs)


engine = create_database_engine()


def check_database_connection() -> None:
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
