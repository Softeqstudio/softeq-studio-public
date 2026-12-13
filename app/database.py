"""Database engine, session factory and initialisation."""
from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from . import config


class Base(DeclarativeBase):
    pass


_is_sqlite = config.DATABASE_URL.startswith("sqlite")

engine = create_engine(
    config.DATABASE_URL,
    connect_args={"check_same_thread": False} if _is_sqlite else {},
    pool_pre_ping=True,
)

if _is_sqlite:

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_connection, _record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    from . import models  # noqa: F401  (register tables)

    Base.metadata.create_all(engine)
    _ensure_inquiry_email_columns()


def _ensure_inquiry_email_columns() -> None:
    """Add email-status columns to existing SQLite databases.

    create_all does not alter existing tables, so a database created before
    email notifications were added needs these columns. Safe to run repeatedly.
    """
    if not _is_sqlite:
        return
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    if "inquiries" not in inspector.get_table_names():
        return
    existing = {col["name"] for col in inspector.get_columns("inquiries")}
    additions = {
        "email_admin_status": "VARCHAR(20) DEFAULT ''",
        "email_customer_status": "VARCHAR(20) DEFAULT ''",
        "email_error": "VARCHAR(300) DEFAULT ''",
    }
    with engine.begin() as conn:
        for name, ddl in additions.items():
            if name not in existing:
                conn.execute(text(f"ALTER TABLE inquiries ADD COLUMN {name} {ddl}"))
