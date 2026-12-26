"""Exercise WardLine's client over loopback HTTP."""

import asyncio
import logging
import tempfile
from io import BytesIO
from uuid import uuid4

import httpx2
import pytest
from conftest import serving
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from wardline.agents_link import Agents, NotSent
from wardline.models import Person
from wardline.practice import create_app

pytestmark = pytest.mark.anyio
QUESTION = "How do I send a study?"
ANSWER = "Practice reply. The real agents will answer from your manual.\n1. First step.\n2. Second step."
CHAT, MESSAGE = "c" * 32, "a" * 32
FIELDS = {
    "name": "Mona Adel",
    "email": "mona.adel@nilecrest.example",
    "product": "PACS",
    "account_id": "a" * 18,
    "version": "5.0.3.1123",
}
FORM = dict(FIELDS, chat_id=CHAT, message_id=MESSAGE)
PNG = b"\x89PNG\r\n\x1a\n"
TICKET = {
    "kind": "ticket",
    "text": "Practice reply.",
    "sources": [],
    "ticket": "00001001",
}


@pytest.fixture
def mona():
    """Create the person without storing an account."""
    return Person(**FIELDS)


@pytest.fixture
def link(practice):
    """Use the real practice endpoints."""
    return Agents(practice, "practice")


@pytest.fixture
def recorder(monkeypatch):
    """Record the wire format and allow each test to control the response."""
    from starlette.formparsers import MultiPartParser

    monkeypatch.setattr(MultiPartParser, "spool_max_size", 0)
    seen = {}
    app = FastAPI()
    app.state.response = JSONResponse(TICKET)

    @app.post("/messages")
    @app.post("/ratings")
    async def record(request: Request):
        """Keep the submitted fields and file in test memory."""
        async with request.form() as form:
            fields = dict(form)
            file = fields.pop("screenshot", None)
            seen.update(
                auth=request.headers["authorization"],
                fields=fields,
                encoding=request.headers["content-type"].split(";")[0],
                file=(file.filename, file.content_type, await file.read())
                if file
                else None,
            )
        return app.state.response

    with serving(app) as url:
        yield Agents(url, "practice"), seen, app.state


async def test_wire(recorder, mona):
    """Send only the specified fields and bearer header on both paths."""
    client, seen, state = recorder
    await client.ask(mona, CHAT, MESSAGE, QUESTION)
    assert seen == {
        "auth": "Bearer practice",
        "fields": dict(FORM, text=QUESTION),
        "encoding": "application/x-www-form-urlencoded",
        "file": None,
    }
    state.response = Response(status_code=204)
    await client.rate(mona, CHAT, MESSAGE, True, False)
    assert seen == {
        "auth": "Bearer practice",
        "fields": dict(FORM, helped="yes", ticket="no"),
        "encoding": "application/x-www-form-urlencoded",
        "file": None,
    }


@pytest.mark.parametrize(
    "name,header,ext,mime",
    [
        ("Ahmed Ali.png", PNG, "png", "image/png"),
        ("Private.png", b"\xff\xd8\xff", "jpg", "image/jpeg"),
    ],
)
async def test_picture(recorder, mona, name, header, ext, mime):
    """Only bytes cross the client boundary, even with a misleading name."""
    client, seen, _ = recorder
    mona.version = None
    picture = header.ljust(9 * 1024 * 1024, b"x")
    file = BytesIO(picture)
    file.name = name
    await client.ask(mona, CHAT, MESSAGE, "", file.read())
    assert seen["encoding"] == "multipart/form-data"
    assert seen["fields"] == dict(FORM, text="", version="")
    assert seen["file"] == (f"screenshot.{ext}", mime, picture)


async def test_answer(link, mona):
    """Return both pages and replay the original even after escalation."""
    result = await link.ask(mona, CHAT, MESSAGE, QUESTION)
    assert (result.kind, result.text, result.ticket) == ("answer", ANSWER, None)
    assert result.sources == [
        {"manual": "PACS manual", "section": "4.2 Practice section", "page": 31},
        {"manual": "PACS manual", "section": "4.3 Practice section", "page": 34},
    ]
    assert await link.ask(mona, CHAT, MESSAGE, QUESTION) == result
    await link.ask(mona, CHAT, uuid4().hex, "problem")
    assert await link.ask(mona, CHAT, MESSAGE, QUESTION) == result


async def test_pending(link, mona):
    """Changing the duplicate body cannot replace a reply already underway."""
    first = asyncio.create_task(link.ask(mona, CHAT, MESSAGE, QUESTION))
    await asyncio.sleep(0.02)
    second = await link.ask(mona, CHAT, MESSAGE, "problem")
    assert second == await first
    assert second.kind == "answer"


async def test_words(link, mona):
    """Use Arabic, case-insensitive keywords and table priority."""
    arabic = await link.ask(mona, CHAT, MESSAGE, "كيف أرسل دراسة؟")
    assert (
        arabic.text
        == "رد تجريبي. سيجيب المساعد الحقيقي من دليل الاستخدام.\n1. الخطوة الأولى.\n2. الخطوة الثانية."
    )
    for text, kind, want in [
        (
            "It is UNCLEAR to me",
            "question",
            "Practice reply. What exactly do you want to do?",
        ),
        (
            "How is the weather?",
            "refusal",
            "Practice reply. I can only help with your PACS, RIS and ERP products.",
        ),
        (
            "busy weather problem unclear",
            "question",
            "Practice reply. What exactly do you want to do?",
        ),
    ]:
        result = await link.ask(mona, CHAT, uuid4().hex, text)
        assert (result.kind, result.text) == (kind, want)


async def test_problem(link, mona):
    """Name the actual team and contact in a practice ticket."""
    mona.product, mona.email = "RIS", "other@example.org"
    result = await link.ask(mona, CHAT, MESSAGE, "We have a problem")
    assert (result.kind, result.ticket) == ("ticket", "00001001")
    assert (
        result.text
        == "Practice reply. This needs an engineer. I've opened a ticket for the RIS team. They'll write to other@example.org."
    )


@pytest.mark.parametrize(
    "text,reason,seconds",
    [("What is the limit?", "limit", 60), ("Is the archive busy?", "busy", 5)],
)
async def test_retry(link, mona, text, reason, seconds):
    """Report the delay once, then let the same id through."""
    with pytest.raises(NotSent) as error:
        await link.ask(mona, CHAT, MESSAGE, text)
    assert (error.value.reason, error.value.seconds) == (reason, seconds)
    assert (await link.ask(mona, CHAT, MESSAGE, text)).kind == "answer"


async def test_ratings(link, mona):
    """Only an explicit ticket request returns a ticket."""
    for helped in [True, False]:
        mid = uuid4().hex
        await link.ask(mona, CHAT, mid, QUESTION)
        assert await link.rate(mona, CHAT, mid, helped, False) is None
    result = await link.rate(mona, CHAT, mid, False, True)
    assert (result.kind, result.ticket) == ("ticket", "00001001")


async def unreachable(call):
    """Incomplete exchanges must be safe to resend."""
    with pytest.raises(NotSent) as error:
        await call
    assert error.value.reason == "unreachable"


async def test_unavailable(mona):
    """Reject bad credentials, late replies and stopped services."""
    with serving(create_app("practice", 2)) as url:
        await unreachable(Agents(url, "wrong").ask(mona, CHAT, MESSAGE, QUESTION))
        await unreachable(Agents(url, "practice", 1).ask(mona, CHAT, MESSAGE, QUESTION))
    await unreachable(Agents(url, "practice").ask(mona, CHAT, MESSAGE, QUESTION))


@pytest.mark.parametrize(
    "bad",
    [
        dict(TICKET, kind="joke"),
        dict(TICKET, ticket=None),
        dict(TICKET, ticket="123"),
        dict(TICKET, text=" "),
        dict(TICKET, sources=[{}]),
        dict(TICKET, kind="answer", ticket=None),
        dict(TICKET, kind="question"),
        {},
        None,
    ],
)
async def test_bad_reply(recorder, mona, bad):
    """Treat structurally incorrect replies as unreachable."""
    client, _, state = recorder
    state.response = JSONResponse(bad)
    await unreachable(client.ask(mona, CHAT, MESSAGE, QUESTION))


async def test_bad_status(recorder, mona):
    """Check delay headers and the status and kind for each operation."""
    client, _, state = recorder
    await unreachable(client.rate(mona, CHAT, MESSAGE, True, False))
    for response in [
        Response(status_code=429),
        Response(status_code=503, headers={"Retry-After": "-1"}),
        Response(status_code=503, headers={"Retry-After": str(2**63)}),
        Response("invalid"),
        Response(status_code=204),
        JSONResponse(TICKET, status_code=201),
    ]:
        state.response = response
        await unreachable(client.ask(mona, CHAT, MESSAGE, QUESTION))
    state.response = JSONResponse(dict(TICKET, kind="question", ticket=None))
    await unreachable(client.rate(mona, CHAT, MESSAGE, False, True))


@pytest.mark.parametrize("startup", [False, True])
async def test_private_logs(mona, caplog, capfd, startup, monkeypatch):
    """Probe all levels, including rejected headers and multipart requests."""
    secret = "test-private-marker"
    # Restore the original handlers before pytest closes its capture streams.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access", "uvicorn.asgi"):
        logger = logging.getLogger(name)
        for attr in ("handlers", "level", "propagate"):
            monkeypatch.setattr(logger, attr, getattr(logger, attr))
    with caplog.at_level(1), caplog.at_level(logging.NOTSET, logger="httpcore2"):
        options = {"log_level": "trace"} if startup else {}
        with serving(create_app(secret, 0), **options) as url:
            logging.getLogger(__name__).debug("capture active")
            client = Agents(url, secret)
            await client.ask(
                mona, CHAT, MESSAGE, "private-message", PNG + b"private-bytes"
            )
            await client.rate(mona, CHAT, MESSAGE, False, True)
            await unreachable(
                Agents(url, secret + "\n").ask(mona, CHAT, MESSAGE, QUESTION)
            )
            async with httpx2.AsyncClient(base_url=url) as http:
                await http.post(
                    "/messages",
                    data=dict(FORM, text="private-message"),
                    files={"screenshot": ("private-file.png", PNG, "image/png")},
                    headers={"Authorization": "Bearer " + secret},
                )
    captured = capfd.readouterr()
    logs = caplog.text + captured.out + captured.err
    assert "capture active" in logs
    exposed = [
        i
        for i, value in enumerate(
            [
                secret,
                mona.name,
                mona.email,
                "private-message",
                "private-bytes",
                "private-file",
            ]
        )
        if value in logs
    ]
    caplog.clear()
    assert not exposed


async def test_validation(practice):
    """Reject invalid ids, products, lengths, ratings and missing fields."""
    async with httpx2.AsyncClient(
        base_url=practice, headers={"Authorization": "Bearer practice"}
    ) as http:
        valid = dict(FORM, text=QUESTION)
        for key in valid:
            data = valid.copy()
            del data[key]
            assert (await http.post("/messages", data=data)).status_code == 422
        for key, value in [
            ("message_id", "A" * 32),
            ("chat_id", "0"),
            ("product", "other"),
            ("email", "invalid"),
            ("name", " "),
            ("name", "a" * 81),
            ("account_id", "?" * 18),
            ("text", "x" * 10001),
        ]:
            assert (
                await http.post("/messages", data=valid | {key: value})
            ).status_code == 422
        for helped, ticket in [("yes", "yes"), ("other", "no"), ("no", "other")]:
            assert (
                await http.post(
                    "/ratings", data=dict(FORM, helped=helped, ticket=ticket)
                )
            ).status_code == 422


async def test_memory_only(practice, monkeypatch):
    """Even an oversized upload must never roll over to disk."""
    rolled = []
    monkeypatch.setattr(
        tempfile.SpooledTemporaryFile, "rollover", lambda file: rolled.append(True)
    )
    async with httpx2.AsyncClient(
        base_url=practice, headers={"Authorization": "Bearer practice"}
    ) as http:
        for size, status in [
            (10 * 1024 * 1024, 200),
            (10 * 1024 * 1024 + 1, 422),
            (0, 422),
        ]:
            files = {
                "screenshot": (
                    "screenshot.png",
                    PNG.ljust(size, b"x")[:size],
                    "image/png",
                )
            }
            response = await http.post(
                "/messages", data=dict(FORM, text=""), files=files
            )
            assert response.status_code == status
        assert not rolled


async def test_docs(practice):
    """Offer both operations without exposing settings or alternate docs."""
    async with httpx2.AsyncClient(base_url=practice) as http:
        page = await http.get("/docs")
        assert page.status_code == 200
        assert "practice" not in page.text
        for path in ["/redoc", "/openapi.json", "/docs/oauth2-redirect"]:
            assert (await http.get(path)).status_code == 404


async def test_examples(practice):
    """Show usable replies on the page instead of random incompatible fields."""
    async with httpx2.AsyncClient(base_url=practice) as http:
        schema = (await http.get("/docs?schema")).json()
    for path, kind in [("/messages", "answer"), ("/ratings", "ticket")]:
        success = schema["paths"][path]["post"]["responses"]["200"]
        example = success["content"]["application/json"]["example"]
        assert example["kind"] == kind
        assert bool(example["sources"]) == (kind == "answer")
        assert bool(example["ticket"]) == (kind == "ticket")


async def test_unicode_limits(link, mona):
    """Count characters in accented input and cite the caller's product."""
    mona.name = "É" * 80
    mona.email = "a" * 68 + "@example.org"
    mona.product = "ERP"
    text = "Étude" * 2000
    answer = await link.ask(mona, CHAT, MESSAGE, text)
    assert answer.text == ANSWER
    assert [source["manual"] for source in answer.sources] == ["ERP manual"] * 2
    assert await link.ask(mona, CHAT, MESSAGE, text) == answer
    assert await link.rate(mona, CHAT, MESSAGE, True) is None


@pytest.mark.parametrize(
    "authorization,status",
    [(None, 401), ("Bearer wrong", 401), ("Bearer practice", 422)],
    ids=["missing", "wrong", "correct"],
)
@pytest.mark.parametrize("path", ["/messages", "/ratings"])
async def test_two_screenshots(practice, authorization, status, path):
    """Require the secret even when the upload exceeds the one-file limit."""
    headers = {"Authorization": authorization} if authorization else {}
    file = ("screenshot", ("screenshot.png", PNG, "image/png"))
    async with httpx2.AsyncClient(base_url=practice, headers=headers) as http:
        response = await http.post(path, data=dict(FORM, text=""), files=[file, file])
    assert response.status_code == status


@pytest.mark.parametrize("path", ["/messages", "/ratings"])
@pytest.mark.parametrize(
    "authorization", [None, "Bearer wrong"], ids=["missing", "wrong"]
)
@pytest.mark.parametrize(
    "encoding,body",
    [
        ("multipart/form-data", b"no boundary"),
        ("application/x-www-form-urlencoded", b"x=y&" * 1001),
    ],
    ids=["missing-boundary", "too-many-fields"],
)
async def test_auth_before_invalid_form(practice, path, authorization, encoding, body):
    """Form parsing errors must never take priority over authentication."""
    headers = {"Content-Type": encoding}
    if authorization:
        headers["Authorization"] = authorization
    async with httpx2.AsyncClient(base_url=practice) as http:
        response = await http.post(path, headers=headers, content=body)
    assert response.status_code == 401


@pytest.mark.parametrize("path", ["/messages", "/ratings"])
@pytest.mark.parametrize(
    "encoding",
    ["multipart/form-data; boundary=demo", "application/x-www-form-urlencoded"],
)
async def test_rejected_body_unread(path, encoding):
    """A 401 must not consume even the first chunk of a submitted form."""
    consumed = False

    async def body():
        """Record when the app requests bytes from the transport."""
        nonlocal consumed
        consumed = True
        yield b"--demo--\r\n"

    transport = httpx2.ASGITransport(app=create_app("practice", 0))
    headers = {"Content-Type": encoding, "Authorization": "Bearer wrong"}
    async with httpx2.AsyncClient(transport=transport, base_url="http://test") as http:
        response = await http.post(path, headers=headers, content=body())
    assert response.status_code == 401
    assert not consumed


async def test_docs_authorization():
    """Keep both Authorize controls usable without publishing the configured secret."""
    secret = "invented-docs-marker"
    with serving(create_app(secret, 0)) as url:
        async with httpx2.AsyncClient(base_url=url) as http:
            schema = await http.get("/docs?schema")
    assert schema.status_code == 200
    assert secret not in schema.text
    spec = schema.json()
    schemes = spec["components"]["securitySchemes"]
    for path in ["/messages", "/ratings"]:
        security = spec["paths"][path]["post"]["security"]
        assert len(security) == 1
        (scheme,) = security[0]
        assert schemes[scheme]["type"] == "http"
        assert schemes[scheme]["scheme"] == "bearer"


@pytest.mark.parametrize(
    "text,source_fields,encoding",
    [
        pytest.param("Send", {"chapter": 2}, "utf-8", id="extra-source-field"),
        pytest.param("\x1c\x1d\x1e\x1f", {}, "utf-8", id="blank-text"),
        pytest.param("Send", {"manual": "\x1c"}, "utf-8", id="blank-manual"),
        pytest.param("Send", {"section": "\x1f"}, "utf-8", id="blank-section"),
        pytest.param("\ud800", {}, "utf-8", id="unpaired-surrogate"),
        pytest.param("Send", {}, "utf-8-sig", id="utf-8-sig"),
        pytest.param("Send", {}, "utf-16", id="utf-16"),
        pytest.param("Send", {}, "utf-32", id="utf-32"),
    ],
)
async def test_incompatible_answers(recorder, mona, text, source_fields, encoding):
    """Both the independent check and the live client must reject these answers."""
    import json

    from test_agents_api import reply as check_reply

    source = {"manual": "PACS manual", "section": "Sending studies", "page": 31}
    answer = {
        "kind": "answer",
        "text": text,
        "sources": [source | source_fields],
        "ticket": None,
    }
    body = json.dumps(answer).encode(encoding)
    client, _, state = recorder
    state.response = Response(body, media_type="application/json")
    with pytest.raises((AssertionError, ValueError)):
        check_reply(httpx2.Response(200, content=body))
    await unreachable(client.ask(mona, CHAT, MESSAGE, QUESTION))
