
import os

from sqlalchemy import create_engine, inspect, text # type: ignore
from sqlalchemy.orm import declarative_base, sessionmaker # type: ignore

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./ndr_rescue.db")

engine = create_engine(
    DATABASE_URL,
    connect_args=(
        {"check_same_thread": False}
        if DATABASE_URL.startswith("sqlite")
        else {}
    )
)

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
    migrations = {
        "context": "TEXT NOT NULL DEFAULT '{}'",
        "outcome": "VARCHAR(50) NOT NULL DEFAULT 'open'",
        "opted_out": "BOOLEAN NOT NULL DEFAULT 0",
        "detected_intent": "VARCHAR(50)",
    }

    with engine.begin() as connection:
        for column, definition in migrations.items():
            if column not in existing:
                connection.execute(text(
                    f"ALTER TABLE conversations ADD COLUMN {column} {definition}"
                ))
