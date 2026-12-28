"""SQLite tables and session setup."""

from datetime import UTC, datetime
from pathlib import Path
from secrets import token_hex
from stat import S_IWOTH

from sqlalchemy import JSON, URL, ForeignKey, Index, UniqueConstraint, create_engine
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    mapped_column,
    relationship,
    sessionmaker,
)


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


class Chat(Base):
    """One person's conversation, closed by a ticket."""

    __tablename__ = "chat"

    id: Mapped[str] = mapped_column(primary_key=True, default=lambda: token_hex(16))
    person_id: Mapped[int] = mapped_column(ForeignKey("person.id"), index=True)
    started: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))
    ticket: Mapped[str | None]


class Message(Base):
    """One turn or reply, ordered by number and updated in change order."""

    __tablename__ = "message"

    id: Mapped[str] = mapped_column(primary_key=True, default=lambda: token_hex(16))
    chat_id: Mapped[str] = mapped_column(ForeignKey("chat.id"))
    number: Mapped[int]
    kind: Mapped[str]
    text: Mapped[str]
    sources: Mapped[list[dict]] = mapped_column(JSON, default=list)
    images: Mapped[list[Image]] = relationship(order_by="Image.number")
    screenshot: Mapped[bool] = mapped_column(default=False)
    about: Mapped[str | None] = mapped_column(ForeignKey("message.id"))
    state: Mapped[str | None] = mapped_column()
    seconds: Mapped[int | None]
    rating: Mapped[str | None]
    created: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))
    change: Mapped[int] = mapped_column(unique=True)

    __table_args__ = (
        UniqueConstraint("chat_id", "number"),
        Index("one_waiting", chat_id, unique=True, sqlite_where=state == "waiting"),
    )


class Image(Base):
    """One numbered image belonging to a support reply."""

    __tablename__ = "image"

    message_id: Mapped[str] = mapped_column(ForeignKey("message.id"), primary_key=True)
    number: Mapped[int] = mapped_column(primary_key=True)
    data: Mapped[bytes] = mapped_column(deferred=True)
