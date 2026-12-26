"""Chat turns, recovery and live updates against a real SQLite file."""

import asyncio
import logging
import re
from secrets import token_hex

import pytest
from sqlalchemy.exc import IntegrityError

from wardline import agents_link, chat
from wardline.agents_link import NotSent, Reply
from wardline.models import Message, Person, open_database

pytestmark = pytest.mark.anyio
PNG = b"\x89PNG\r\n\x1a\nprivate-image"
SOURCE = {"manual": "PACS manual", "section": "Send", "page": 31}
ANSWER = Reply(kind="answer", text="Choose Send", sources=[SOURCE], ticket=None)
TICKET = Reply(kind="ticket", text="PACS team", sources=[], ticket="00001001")


class Agents:
    """Control only the external calls."""

    def __init__(self):
        self.messages = []
        self.ratings = []
        self.rating_started = asyncio.Event()
        self.rating_ready = asyncio.Event()
        self.rating_ready.set()
        self.ready = asyncio.Event()
        self.ready.set()
        self.result = ANSWER

    async def ask(self, person, chat_id, message_id, text, screenshot=None):
        self.messages.append((person.id, chat_id, message_id, text, screenshot))
        await self.ready.wait()
        if isinstance(self.result, BaseException):
            raise self.result
        return self.result

    async def rate(self, person, chat_id, message_id, helped, ticket=False):
        self.ratings.append((person.id, chat_id, message_id, helped, ticket))
        self.rating_started.set()
        await self.rating_ready.wait()
        await asyncio.sleep(0)
        await self.ready.wait()
        if isinstance(self.result, Exception):
            raise self.result
        return TICKET if ticket else None


@pytest.fixture
def agents():
    return Agents()


@pytest.fixture
def people(sessions):
    """Give each test twenty independent demo logins."""
    with sessions.begin() as db:
        for i in range(1, 21):
            email = f"demo{i}@example.org"
            db.add(
                Person(
                    id=i,
                    name="Mona Adel",
                    email=email,
                    _email_key=email,
                    password_hash="!",
                    customer="Nile Crest Hospital",
                    branch="Cairo",
                    product="PACS",
                    account_id="001000000000000001",
                )
            )
    return sessions


@pytest.fixture
async def chats(people, agents):
    engine = chat.Chats(people, agents)
    await engine.start()
    try:
        yield engine
    finally:
        await engine.stop()


@pytest.fixture
async def cid(chats):
    return (await chats.latest(1)).id


async def finish(chats, cid, person=1):
    """Wait for the background turn through the public change feed."""
    async with asyncio.timeout(3):
        while True:
            _, rows, cursor = await chats.read(person, cid)
            if all(row.state != "waiting" for row in rows):
                return rows
            await chats.changes(person, cid, cursor)


async def answer(chats, cid):
    """Return the newly answered pair."""
    await chats.send(1, cid, token_hex(16), "Hello")
    return (await finish(chats, cid))[-2:]


async def test_reopen_and_new(chats, cid):
    assert re.fullmatch("[0-9a-f]{32}", cid)
    assert (await chats.latest(1)).id == (await chats.new(1)).id == cid
    assert (await chats.read(1, cid)).messages == []
    await answer(chats, cid)
    other = (await chats.new(1)).id
    assert other != cid
    assert (await chats.new(1)).id == (await chats.latest(1)).id == other
    assert (await chats.read(1, other)).messages == []
    assert len((await chats.read(1, cid)).messages) == 2


async def test_wait_and_reply(chats, cid, agents, sessions):
    agents.ready.clear()
    mid = token_hex(16)
    await chats.send(1, cid, mid, "Hello")
    _, (sent,), cursor = await chats.read(1, cid)
    assert (sent.id, sent.state, sent.text) == (mid, "waiting", "Hello")
    with pytest.raises(IntegrityError), sessions.begin() as db:
        db.add(
            Message(
                chat_id=cid,
                id=token_hex(16),
                number=2,
                kind="message",
                text="second",
                state="waiting",
                screenshot=False,
                sources=[],
                change=cursor + 1,
                created=sent.created,
            )
        )
    agents.ready.set()
    sent, reply = await finish(chats, cid)
    assert sent.state == "answered" and sent.change > cursor
    assert reply.number > sent.number and reply.change > sent.change
    assert re.fullmatch("[0-9a-f]{32}", reply.id)
    assert (reply.kind, reply.about, reply.text, reply.sources) == (
        "answer",
        mid,
        "Choose Send",
        [SOURCE],
    )


@pytest.mark.parametrize("duplicate", [True, False])
async def test_two_tabs(chats, cid, agents, duplicate):
    agents.ready.clear()
    mid = token_hex(16)
    results = await asyncio.gather(
        chats.send(1, cid, mid, "Hello"),
        chats.send(1, cid, mid if duplicate else token_hex(16), "Hello"),
        return_exceptions=True,
    )
    assert results[0] is None
    if duplicate:
        assert results[1] is None
    else:
        assert isinstance(results[1], chat.Refused)
        assert results[1].message == "Wait for the reply first."
    agents.ready.set()
    assert len(await finish(chats, cid)) == 2
    assert agents.messages == [(1, cid, mid, "Hello", None)]


async def test_twenty_chats(chats, agents):
    async def turn(i):
        cid = (await chats.latest(i)).id
        await chats.send(i, cid, token_hex(16), str(i))
        sent, reply = await finish(chats, cid, i)
        assert sent.text == str(i) and reply.about == sent.id
        assert (i, cid, sent.id, str(i), None) in agents.messages
        return sent.change, reply.change

    changes = await asyncio.gather(*(turn(i) for i in range(1, 21)))
    assert len({n for pair in changes for n in pair}) == 40


@pytest.mark.parametrize(
    "state,seconds", [("limit", 60), ("busy", 5), ("unreachable", None)]
)
async def test_retry(chats, cid, agents, state, seconds):
    agents.result = NotSent(state, seconds)
    mid = token_hex(16)
    await chats.send(1, cid, mid, "Hello")
    (failed,) = await finish(chats, cid)
    assert (failed.state, failed.seconds, failed.text) == (state, seconds, "Hello")
    agents.result = ANSWER
    await chats.send_again(1, mid)
    sent, reply = await finish(chats, cid)
    assert sent.state == "answered" and sent.seconds is None and reply.about == mid
    assert agents.messages == [(1, cid, mid, "Hello", None)] * 2


@pytest.mark.parametrize("call_started", [False, True])
async def test_restart(chats, cid, sessions, agents, call_started):
    agents.ready.clear()
    mid = token_hex(16)
    await chats.send(1, cid, mid, "Hello")
    if call_started:
        await asyncio.sleep(0)
    cursor = (await chats.read(1, cid)).change
    async with asyncio.timeout(2):
        await chats.stop()
    restarted = chat.Chats(sessions, agents)
    await restarted.start()
    try:
        (failed,) = await finish(restarted, cid)
        assert failed.state == "unreachable" and failed.change > cursor
        agents.ready.set()
        await restarted.send_again(1, mid)
        assert len(await finish(restarted, cid)) == 2
    finally:
        await restarted.stop()


async def test_practice_restart(people, practice, database):
    """Reopen the SQLite file and retry an interrupted HTTP turn."""
    link = agents_link.Agents(practice, "practice")
    engine = chat.Chats(people, link)
    await engine.start()
    try:
        cid = (await engine.latest(1)).id
        for question, prefix in [
            ("How do I send a study?", "Practice reply."),
            ("كيف أرسل الدراسة؟", "رد تجريبي."),
        ]:
            await engine.send(1, cid, token_hex(16), question)
            sent, reply = (await finish(engine, cid))[-2:]
            assert sent.text == question and sent.state == "answered"
            assert reply.kind == "answer" and reply.text.startswith(prefix)
            assert len(reply.sources) == 2 and reply.about == sent.id

        mid = token_hex(16)
        await engine.send(1, cid, mid, "How do I print?")
        await asyncio.sleep(0)
        assert (await engine.read(1, cid)).messages[-1].state == "waiting"
    finally:
        async with asyncio.timeout(2):
            await engine.stop()

    link = agents_link.Agents(practice, "practice")
    restarted = chat.Chats(open_database(database), link)
    await restarted.start()
    try:
        failed = (await restarted.read(1, cid)).messages[-1]
        assert (failed.id, failed.state) == (mid, "unreachable")
        await restarted.send_again(1, mid)
        rows = await finish(restarted, cid)
        assert len(rows) == 6
        assert rows[-2].id == rows[-1].about == mid
        assert rows[-2].state == "answered" and rows[-1].kind == "answer"
    finally:
        await restarted.stop()


async def test_private(chats, cid, agents):
    sent, reply = await answer(chats, cid)
    await chats.rate(1, reply.id, "no")
    other = (await chats.latest(2)).id
    for method, args in [
        (chats.read, (cid,)),
        (chats.changes, (cid, 0)),
        (chats.send, (cid, token_hex(16), "Hi")),
        (chats.send, (other, sent.id, "Hi")),
        (chats.send_again, (sent.id,)),
        (chats.rate, (reply.id, "declined")),
        (chats.request_ticket, (reply.id, token_hex(16))),
    ]:
        with pytest.raises(chat.NotFound):
            await method(2, *args)
    assert len(agents.ratings) == len(agents.messages) == 1


@pytest.mark.parametrize("mid", ["abc", "A" * 32, "0" * 31 + "g"])
async def test_bad_id(chats, cid, mid):
    with pytest.raises(chat.NotFound):
        await chats.send(1, cid, mid, "Hi")
    assert (await chats.read(1, cid)).messages == []


@pytest.mark.parametrize(
    "text,image,error",
    [
        ("   ", None, "Write a message or add a screenshot."),
        ("a" * 10001, None, "Write at most 10,000 characters."),
        ("", b"GIF89a", "Add a PNG or JPEG image."),
        ("", PNG.ljust(10485761), "The screenshot is larger than 10 MB."),
    ],
)
async def test_invalid_content(chats, cid, text, image, error):
    with pytest.raises(chat.Refused) as exc:
        await chats.send(1, cid, token_hex(16), text, image)
    assert exc.value.message == error
    assert (await chats.read(1, cid)).messages == []


async def test_log(chats, cid, agents):
    log = ("<b>س</b>\n\n   line\n" * 50).ljust(9999, "س") + "!"
    await chats.send(1, cid, token_hex(16), "  " + log.replace("\n", "\r\n") + "\r\n")
    sent, _ = await finish(chats, cid)
    assert sent.text == agents.messages[0][3] == log


async def test_repeated_log(chats, cid, agents):
    """Identical text is a new turn only with a fresh id."""
    log = "\n".join(["<b>École</b>", "", "   سطر", "café 📝"] * 50)
    for _ in range(2):
        mid = token_hex(16)
        await chats.send(1, cid, mid, log.replace("\n", "\r\n"))
        await finish(chats, cid)
        await chats.send(1, cid, mid, log)
    assert [row.text for row in (await finish(chats, cid))[::2]] == [log, log]
    assert [call[3] for call in agents.messages] == [log, log]


async def test_empty_and_very_long(chats, cid, agents):
    for text, error in [
        ("", "Write a message or add a screenshot."),
        ("\t\r\n\u00a0", "Write a message or add a screenshot."),
        ("é" * 100_000, "Write at most 10,000 characters."),
    ]:
        with pytest.raises(chat.Refused) as exc:
            await chats.send(1, cid, token_hex(16), text)
        assert exc.value.message == error
    assert (await chats.read(1, cid)).messages == []
    assert agents.messages == []


async def test_invalid_ticket_ids(chats, cid, agents):
    """A rejected request must leave the earlier No intact."""
    _, reply = await answer(chats, cid)
    await chats.rate(1, reply.id, "no")
    other = (await chats.latest(2)).id
    foreign = token_hex(16)
    await chats.send(2, other, foreign, "Hello")
    await finish(chats, other, 2)
    for mid in ("abc", foreign, reply.id):
        with pytest.raises(chat.NotFound):
            await chats.request_ticket(1, reply.id, mid)
    _, rated = await finish(chats, cid)
    assert rated.rating == "no" and len(agents.ratings) == 1


async def test_image(chats, cid, agents, database):
    agents.result = NotSent()
    mid = token_hex(16)
    await chats.send(1, cid, mid, "", PNG)
    (failed,) = await finish(chats, cid)
    assert failed.screenshot and agents.messages == [(1, cid, mid, "", PNG)]
    with pytest.raises(chat.Refused) as exc:
        await chats.send_again(1, mid)
    assert exc.value.message == "Add the screenshot again, then press Send again."
    agents.result = ANSWER
    jpeg = b"\xff\xd8\xff".ljust(10485760)
    await chats.send_again(1, mid, jpeg)
    assert len(await finish(chats, cid)) == 2
    assert agents.messages[-1][-1] == jpeg
    for path in database.parent.rglob("*"):
        if path.is_file():
            assert PNG not in path.read_bytes() and jpeg not in path.read_bytes()


async def test_ratings(chats, cid, agents):
    first, yes = await answer(chats, cid)
    second, no = await answer(chats, cid)
    await chats.rate(1, yes.id, "yes")
    await chats.rate(1, yes.id, "no")
    with pytest.raises(chat.NotFound):
        await chats.request_ticket(1, yes.id, token_hex(16))
    await chats.rate(1, no.id, "no")
    await chats.rate(1, no.id, "declined")
    _, a, _, b = await finish(chats, cid)
    assert (a.rating, b.rating) == ("yes", "declined")
    assert agents.ratings == [
        (1, cid, first.id, True, False),
        (1, cid, second.id, False, False),
    ]


async def test_race_to_rate(chats, cid, agents):
    sent, reply = await answer(chats, cid)
    await asyncio.gather(chats.rate(1, reply.id, "yes"), chats.rate(1, reply.id, "no"))
    assert (await finish(chats, cid))[1].rating == "yes"
    assert agents.ratings == [(1, cid, sent.id, True, False)]


async def test_rating_failure(chats, cid, agents):
    _, reply = await answer(chats, cid)
    agents.result = NotSent()
    with pytest.raises(chat.Refused) as exc:
        await chats.rate(1, reply.id, "no")
    assert exc.value.message == "Not saved. Try again in a moment."
    assert (await finish(chats, cid))[1].rating is None
    agents.result = ANSWER
    await chats.rate(1, reply.id, "yes")
    assert (await finish(chats, cid))[1].rating == "yes"


@pytest.mark.parametrize("retry", [False, True])
async def test_ticket(chats, cid, agents, retry):
    sent, reply = await answer(chats, cid)
    await chats.rate(1, reply.id, "no")
    mid = token_hex(16)
    agents.ready.clear()
    await chats.request_ticket(1, reply.id, mid)
    _, rated, request = (await chats.read(1, cid)).messages
    assert rated.rating == "ticket"
    assert (request.kind, request.id, request.state, request.about, request.text) == (
        "request",
        mid,
        "waiting",
        sent.id,
        "Open a ticket for an engineer.",
    )
    if retry:
        agents.result = NotSent()
        agents.ready.set()
        _, rated, failed = await finish(chats, cid)
        assert rated.rating == "ticket" and failed.state == "unreachable"
        agents.result = ANSWER
        await chats.send_again(1, mid)
    agents.ready.set()
    _, _, request, ticket = await finish(chats, cid)
    assert request.state == "answered" and ticket.kind == "ticket"
    assert (await chats.latest(1)).ticket == "00001001"
    assert agents.ratings == [(1, cid, sent.id, False, False)] + [
        (1, cid, sent.id, False, True)
    ] * (2 if retry else 1)
    for method, args in [
        (chats.send, (cid, token_hex(16), "Hi")),
        (chats.send_again, (mid,)),
        (chats.rate, (reply.id, "yes")),
        (chats.request_ticket, (reply.id, token_hex(16))),
    ]:
        with pytest.raises(chat.Refused) as exc:
            await method(1, *args)
        assert exc.value.message == "This chat has a ticket. Start a new chat."


async def test_missed_changes(chats, cid, agents):
    _, reply = await answer(chats, cid)
    cursor = reply.change
    await answer(chats, cid)
    await chats.rate(1, reply.id, "yes")
    async with asyncio.timeout(2):
        _, rows, change = await chats.changes(1, cid, cursor)
    assert [(r.kind, r.rating, r.state) for r in rows] == [
        ("answer", "yes", None),
        ("message", None, "answered"),
        ("answer", None, None),
    ]
    assert change == rows[0].change > rows[-1].change


async def test_unexpected_failure_stays_private(chats, cid, agents, caplog):
    caplog.set_level(logging.DEBUG)
    caplog.set_level(logging.DEBUG, logger="sqlalchemy.engine.Engine")
    private = ("Mona Adel", "demo1@example.org", "private question", "private-image")
    agents.result = RuntimeError(" ".join(private))
    await chats.send(1, cid, token_hex(16), private[2], PNG)
    (failed,) = await finish(chats, cid)
    assert failed.state == "unreachable"
    await asyncio.sleep(0)
    for value in private:
        assert value not in caplog.text


def test_chat_tables(sessions):
    """A database opened for accounts must also support chats."""
    from sqlalchemy import inspect

    with sessions() as db:
        schema = inspect(db.connection())
        assert {"chat", "message"} <= set(schema.get_table_names())
        for table, fields in [
            ("chat", "id person_id started ticket"),
            (
                "message",
                (
                    "id chat_id number kind text sources screenshot about "
                    "state seconds rating created change"
                ),
            ),
        ]:
            assert {c["name"] for c in schema.get_columns(table)} == set(fields.split())


async def test_question_refusal_then_direct_ticket(chats, cid, agents):
    for kind in ("question", "refusal"):
        agents.result = Reply(kind=kind, text="Practice reply", sources=[], ticket=None)
        sent, reply = await answer(chats, cid)
        assert (sent.state, reply.kind, reply.sources) == ("answered", kind, [])
        with pytest.raises(chat.NotFound):
            await chats.rate(1, reply.id, "no")
    agents.result = TICKET
    sent, reply = await answer(chats, cid)
    assert reply.kind == "ticket" and reply.about == sent.id
    assert (await chats.read(1, cid)).chat.ticket == "00001001"
    with pytest.raises(chat.Refused):
        await chats.send(1, cid, token_hex(16), "Hello")


async def test_rating_accepted_after_ticket(chats, cid, agents):
    """Closing a chat must preserve feedback already sent to support."""
    sent, reply = await answer(chats, cid)
    agents.rating_ready.clear()
    rating = asyncio.create_task(chats.rate(1, reply.id, "yes"))
    try:
        async with asyncio.timeout(2):
            await agents.rating_started.wait()
        agents.result = TICKET
        await answer(chats, cid)
        closed = await chats.read(1, cid)
        assert closed.chat.ticket == "00001001"
    finally:
        agents.rating_ready.set()
        await rating
    update = await chats.read(1, cid)
    assert update.messages[1].rating == "yes"
    assert update.messages[1].change > closed.change
    with pytest.raises(chat.Refused):
        await chats.rate(1, reply.id, "no")
    assert agents.ratings == [(1, cid, sent.id, True, False)]


@pytest.mark.parametrize("reason", ["limit", "busy"])
async def test_unrepresentable_delay(chats, cid, agents, reason):
    """An invalid delay must leave the same message immediately retryable."""
    agents.result = NotSent(reason, 2**63)
    mid = token_hex(16)
    await chats.send(1, cid, mid, "Hello")
    (failed,) = await finish(chats, cid)
    assert (failed.state, failed.seconds) == ("unreachable", None)
    agents.result = ANSWER
    await chats.send_again(1, mid)
    sent, reply = await finish(chats, cid)
    assert sent.state == "answered" and reply.about == mid


def page_reply(page):
    """Build an answer with a specific source page."""
    return Reply(
        kind="answer",
        text="Choose Send",
        sources=[dict(SOURCE, page=page)],
        ticket=None,
    )


async def test_large_json_page(chats, cid, agents):
    """Source pages that fit JSON should survive without truncation."""
    agents.result = page_reply(2**63)
    _, reply = await answer(chats, cid)
    assert reply.sources[0]["page"] == 2**63


@pytest.mark.parametrize("failure", ["page", "cancelled"])
async def test_interrupted_delivery(chats, cid, agents, failure, caplog):
    """A failed reply write or cancelled call must release the waiting turn."""
    caplog.set_level(logging.DEBUG)
    agents.result = (
        page_reply(10**5000) if failure == "page" else asyncio.CancelledError()
    )
    mid = token_hex(16)
    await chats.send(1, cid, mid, "private question")
    cursor = (await chats.read(1, cid)).change
    (failed,) = await finish(chats, cid)
    assert failed.change > cursor and failed.state == "unreachable"
    assert failed.seconds is None and failed.text == "private question"
    assert "private question" not in caplog.text
    agents.result = ANSWER
    await chats.send_again(1, mid)
    sent, reply = await finish(chats, cid)
    assert sent.state == "answered" and reply.about == mid
