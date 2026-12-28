"""Persist chat turns and wake live readers when a turn changes."""

import asyncio
import logging
import re
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import NamedTuple
from weakref import WeakValueDictionary

from sqlalchemy import func, select, text
from sqlalchemy.orm import selectinload, sessionmaker

from wardline.agents_link import IMAGE_HEADERS, MAX_IMAGE, Agents, NotSent
from wardline.models import Chat, Image, Message, Person

# SQLAlchemy hides bound parameters but still traces returned rows at DEBUG.
logging.getLogger("sqlalchemy.engine.Engine").addFilter(
    lambda record: record.levelno > logging.DEBUG
)


class NotFound(Exception):
    """The signed-in person has no such chat or message."""


class Refused(Exception):
    """An action the person can correct."""

    def __init__(self, message: str):
        """Keep the explanation for the page."""
        super().__init__(message)
        self.message = message


class Update(NamedTuple):
    """One snapshot for the page or a live event."""

    chat: Chat
    messages: list[Message]
    change: int


def _chat(db, person_id, chat_id):
    """Look up only the signed-in person's chat."""
    chat = db.get(Chat, chat_id)
    if not chat or chat.person_id != person_id:
        raise NotFound
    return chat


def _open(chat):
    """A ticket ends the conversation."""
    if chat.ticket:
        raise Refused("This chat has a ticket. Start a new chat.")


def _message(db, person_id, mid):
    """Find the target of a retry or rating in an open chat."""
    row = db.get(Message, mid)
    if not row:
        raise NotFound
    _open(_chat(db, person_id, row.chat_id))
    return row


def _available(db, cid):
    """Allow only one outstanding turn in each chat."""
    if db.scalar(
        select(Message.id).where(Message.chat_id == cid, Message.state == "waiting")
    ):
        raise Refused("Wait for the reply first.")


def _image(image):
    """Check the bytes without accepting a filename."""
    if image is None:
        return
    if len(image) > MAX_IMAGE:
        raise Refused("The screenshot is larger than 10 MB.")
    if not image.startswith(IMAGE_HEADERS):
        raise Refused("Add a PNG or JPEG image.")


def _changed(db, row):
    """Allocate a database-wide change under the write lock."""
    row.change = (db.scalar(select(func.max(Message.change))) or 0) + 1
    db.add(row)
    db.flush()


def _append(db, cid, **fields):
    """Append in writing order even when retrying an older message."""
    last = db.scalar(select(func.max(Message.number)).where(Message.chat_id == cid))
    row = Message(chat_id=cid, number=(last or 0) + 1, **fields)
    _changed(db, row)
    return row


class Chats:
    """One engine shared by all pages in the app process."""

    def __init__(self, sessions: sessionmaker, agents: Agents):
        """Keep in-flight calls independent of the pages that started them."""
        self.sessions = sessions
        self.agents = agents
        self._tasks = set()
        self._retry_ids = {}
        self._ratings = WeakValueDictionary()
        self._event = asyncio.Event()

    @contextmanager
    def _write(self):
        """Take SQLite's write lock before reading any counters."""
        with self.sessions(expire_on_commit=False) as db, db.begin():
            db.execute(text("BEGIN IMMEDIATE"))
            yield db
        self._event.set()
        self._event = asyncio.Event()

    async def start(self):
        """Make interrupted turns available for manual retry."""
        with self._write() as db:
            for row in db.scalars(select(Message).where(Message.state == "waiting")):
                row.state = "unreachable"
                _changed(db, row)

    async def stop(self):
        """Cancel outstanding calls without waiting for their deadlines."""
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    async def latest(self, person_id, *, fresh=False):
        """Open the last chat, creating an empty one if needed."""
        with self._write() as db:
            last_input = (
                select(func.max(Message.created))
                .where(
                    Message.chat_id == Chat.id, Message.kind.in_(("message", "request"))
                )
                .scalar_subquery()
            )
            chat = db.scalar(
                select(Chat)
                .where(Chat.person_id == person_id)
                .order_by(func.coalesce(last_input, Chat.started).desc())
                .limit(1)
            )
            if not chat or (
                fresh
                and db.scalar(select(Message.id).where(Message.chat_id == chat.id))
            ):
                chat = Chat(person_id=person_id)
                db.add(chat)
        return chat

    async def new(self, person_id):
        """Reuse the latest chat if it is empty."""
        return await self.latest(person_id, fresh=True)

    async def read(self, person_id, chat_id, after=0):
        """Read current rows in writing order and derive the cursor from them."""
        with self.sessions() as db:
            db.execute(text("BEGIN"))
            chat = _chat(db, person_id, chat_id)
            rows = db.scalars(
                select(Message)
                .where(Message.chat_id == chat_id, Message.change > after)
                .options(selectinload(Message.images))
                .order_by(Message.number)
            ).all()
            for row in rows:
                row.retry_id = self._retry_ids.get(row.id, "")
            return Update(chat, rows, max((r.change for r in rows), default=after))

    def image(self, person_id, message_id, number):
        """Select the bytes only for an image in this person's chat."""
        with self.sessions() as db:
            data = db.scalar(
                select(Image.data)
                .join(Message)
                .join(Chat)
                .where(
                    Chat.person_id == person_id,
                    Image.message_id == message_id,
                    Image.number == number,
                )
            )
            if data is None:
                raise NotFound
            return data

    async def changes(self, person_id, chat_id, after):
        """Catch up before sleeping so reconnects cannot miss a commit."""
        while True:
            event = self._event
            update = await self.read(person_id, chat_id, after)
            if update.messages:
                return update
            await event.wait()

    async def send(self, person_id, chat_id, message_id, text, screenshot=None):
        """Save one message before returning control to the page."""
        with self._write() as db:
            chat = _chat(db, person_id, chat_id)
            if not re.fullmatch("[0-9a-f]{32}", message_id):
                raise NotFound
            existing = db.get(Message, message_id)
            if existing and (existing.chat_id != chat_id or existing.kind != "message"):
                raise NotFound
            _open(chat)
            if existing:
                return
            _available(db, chat_id)
            text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
            if not text and screenshot is None:
                raise Refused("Write a message or add a screenshot.")
            if len(text) > 10000:
                raise Refused("Write at most 10,000 characters.")
            _image(screenshot)
            row = _append(
                db,
                chat_id,
                id=message_id,
                kind="message",
                text=text,
                screenshot=screenshot is not None,
                state="waiting",
            )
        self._schedule(person_id, row, screenshot)

    async def send_again(
        self, person_id, message_id, screenshot=None, *, retry_id="", change=None
    ):
        """Keep the original turn and API id on retry."""
        with self._write() as db:
            row = _message(db, person_id, message_id)
            _available(db, row.chat_id)
            if change is not None and str(row.change) != change:
                raise NotFound
            if row.state not in ("busy", "limit", "unreachable"):
                raise NotFound
            if row.screenshot and screenshot is None:
                raise Refused("Add the screenshot again, then press Send again.")
            if not row.screenshot and screenshot is not None:
                raise NotFound
            _image(screenshot)
            row.state, row.seconds = "waiting", None
            row.created = datetime.now(UTC)
            _changed(db, row)
        # Only the tab that made this retry may consume its draft on live delivery.
        self._retry_ids[message_id] = retry_id
        self._schedule(person_id, row, screenshot)

    def _schedule(self, person_id, row, screenshot=None):
        """Retain each task only until its call finishes."""
        task = asyncio.create_task(self._deliver(person_id, row, screenshot))
        self._tasks.add(task)
        task.add_done_callback(self._done)

    def _done(self, task):
        """Never let the event loop log private exception details."""
        self._tasks.discard(task)
        if not task.cancelled():
            task.exception()

    async def _deliver(self, person_id, row, screenshot):
        """Recover in a fresh transaction if the call or its write fails."""
        mid = row.id
        try:
            await self._attempt(person_id, row, screenshot)
        except (Exception, asyncio.CancelledError) as error:
            with self._write() as db:
                pending = db.get(Message, mid)
                pending.state, pending.seconds = "unreachable", None
                _changed(db, pending)
            if isinstance(error, asyncio.CancelledError):
                raise

    async def _attempt(self, person_id, row, screenshot):
        """Call support outside the transaction and save one complete outcome."""
        reply = None
        state, seconds = "answered", None
        try:
            with self.sessions() as db:
                person = db.get(Person, person_id)
            if row.kind == "request":
                reply = await self.agents.rate(
                    person, row.chat_id, row.about, False, True
                )
            else:
                reply = await self.agents.ask(
                    person, row.chat_id, row.id, row.text, screenshot
                )
        except NotSent as error:
            state, seconds = error.reason, error.seconds

        with self._write() as db:
            row.state, row.seconds = state, seconds
            _changed(db, row)
            if reply:
                _append(
                    db,
                    row.chat_id,
                    kind=reply.kind,
                    text=reply.text,
                    sources=reply.sources,
                    images=[
                        Image(number=i, data=data)
                        for i, data in enumerate(reply.images, 1)
                    ],
                    about=row.id,
                )
                if reply.ticket:
                    db.get(Chat, row.chat_id).ticket = reply.ticket

    async def rate(self, person_id, answer_id, rating):
        """Serialize choices for the same answer across the agents call."""
        async with self._ratings.setdefault(answer_id, asyncio.Lock()):
            with self.sessions() as db:
                answer = _message(db, person_id, answer_id)
                if answer.kind != "answer" or rating not in ("yes", "no", "declined"):
                    raise NotFound
                if rating == "declined":
                    if answer.rating != "no":
                        raise NotFound
                elif answer.rating:
                    return
                person = db.get(Person, person_id)
            if rating != "declined":
                try:
                    await self.agents.rate(
                        person, answer.chat_id, answer.about, rating == "yes"
                    )
                except Exception:  # noqa: BLE001 - never expose agents exceptions to logs
                    raise Refused("Not saved. Try again in a moment.") from None
            with self._write() as db:
                # The agents accepted this choice even if a ticket arrived meanwhile.
                answer.rating = rating
                _changed(db, answer)

    async def request_ticket(self, person_id, answer_id, message_id):
        """Record the choice and the retryable request in one transaction."""
        async with self._ratings.setdefault(answer_id, asyncio.Lock()):
            with self._write() as db:
                answer = _message(db, person_id, answer_id)
                if answer.kind != "answer" or answer.rating != "no":
                    raise NotFound
                if not re.fullmatch("[0-9a-f]{32}", message_id) or db.get(
                    Message, message_id
                ):
                    raise NotFound
                _available(db, answer.chat_id)
                answer.rating = "ticket"
                _changed(db, answer)
                row = _append(
                    db,
                    answer.chat_id,
                    id=message_id,
                    kind="request",
                    text="Open a ticket for an engineer.",
                    about=answer.about,
                    state="waiting",
                )
            self._schedule(person_id, row)
