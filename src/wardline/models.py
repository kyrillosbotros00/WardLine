"""SQLite tables and session setup."""

from pathlib import Path
from stat import S_IWOTH

from sqlalchemy import URL, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


class Base(DeclarativeBase):
    """Shared metadata for the database tables."""


def _private_storage(database: Path) -> None:
    """Restrict the dedicated data folder and SQLite files to their owner."""
    folder = database.parent
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if folder.stat().st_mode & S_IWOTH:
        raise ValueError("Choose a private folder for WardLine data.")
    folder.chmod(0o700)
    for suffix in ("", "-journal", "-wal", "-shm"):
        path = database.with_name(database.name + suffix)
        if path.is_symlink():
            raise ValueError("Choose a private folder without database file links.")
        if path.exists():
            path.chmod(0o600, follow_symlinks=False)
    if not database.exists():
        database.touch(mode=0o600)


def open_database(database: Path) -> sessionmaker:
    """Create missing tables and return a session factory."""
    _private_storage(database)
    url = URL.create("sqlite", database=str(database))
    engine = create_engine(url, hide_parameters=True)
    Base.metadata.create_all(engine)
    return sessionmaker(engine)


class Person(Base):
    """A login linked to one product at one customer branch."""

    __tablename__ = "person"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    email: Mapped[str]
    _email_key: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str]
    account_id: Mapped[str]
    customer: Mapped[str]
    branch: Mapped[str]
    product: Mapped[str]
    version: Mapped[str | None]
