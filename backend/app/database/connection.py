"""Database engine and connection helpers."""

import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

load_dotenv(Path(__file__).resolve().parents[2] / ".env")


def _database_url() -> str:
    environment = os.getenv("ENVIRONMENT", "development").lower()
    configured = os.getenv("DATABASE_URL")
    if configured:
        return configured
    if environment in {"production", "staging"}:
        raise RuntimeError("DATABASE_URL is required in production and staging")
    return "sqlite:///./trafficwatch.db"


def create_database_engine() -> Engine:
    url = _database_url()
    kwargs = {"pool_pre_ping": True, "pool_recycle": 300}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    else:
        if url.startswith("postgres://"):
            url = url.replace("postgres://", "postgresql+psycopg://", 1)
        elif url.startswith("postgresql://"):
            url = url.replace("postgresql://", "postgresql+psycopg://", 1)
        kwargs.update(pool_size=5, max_overflow=5)
    return create_engine(url, **kwargs)


engine = create_database_engine()


def check_database_connection() -> None:
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
