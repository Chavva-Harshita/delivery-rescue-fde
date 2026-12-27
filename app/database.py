
import os

from sqlalchemy import create_engine, inspect, text # type: ignore
from sqlalchemy.orm import declarative_base, sessionmaker # type: ignore
from sqlalchemy.pool import NullPool # type: ignore


def resolve_database_url():
    database_url = os.getenv("DATABASE_URL")
    is_vercel = os.getenv("VERCEL", "").lower() in {"1", "true"}

    if database_url and database_url.startswith("postgres://"):
        database_url = "postgresql://" + database_url[len("postgres://"):]

    if is_vercel:
        if not database_url:
            raise RuntimeError(
                "Vercel requires DATABASE_URL for persistent PostgreSQL storage"
            )
        if not database_url.startswith(("postgresql://", "postgresql+psycopg2://")):
            raise RuntimeError(
                "Vercel serverless deployments cannot use SQLite; configure PostgreSQL DATABASE_URL"
            )

    return database_url or "sqlite:///./ndr_rescue.db"


IS_VERCEL = os.getenv("VERCEL", "").lower() in {"1", "true"}
DATABASE_URL = resolve_database_url()
engine_options = {
    "pool_pre_ping": True,
    "hide_parameters": True,
}
if DATABASE_URL.startswith("sqlite"):
    engine_options["connect_args"] = {"check_same_thread": False}
elif IS_VERCEL:
    engine_options["poolclass"] = NullPool

engine = create_engine(DATABASE_URL, **engine_options)

# Create database sessions
SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)

# Base class for database models
Base = declarative_base()


def ensure_backward_compatible_schema():
    """
    Add newly introduced conversation columns without touching existing rows.
    """
    inspector = inspect(engine)
    if "conversations" not in inspector.get_table_names():
        return

    existing = {column["name"] for column in inspector.get_columns("conversations")}
    boolean_default = "0" if engine.dialect.name == "sqlite" else "FALSE"
    migrations = {
        "context": "TEXT NOT NULL DEFAULT '{}'",
        "outcome": "VARCHAR(50) NOT NULL DEFAULT 'open'",
        "opted_out": f"BOOLEAN NOT NULL DEFAULT {boolean_default}",
        "detected_intent": "VARCHAR(50)",
    }

    with engine.begin() as connection:
        for column, definition in migrations.items():
            if column not in existing:
                connection.execute(text(
                    f"ALTER TABLE conversations ADD COLUMN {column} {definition}"
                ))


def initialize_database():
    from app import models

    ensure_backward_compatible_schema()
    models.Base.metadata.create_all(bind=engine)
