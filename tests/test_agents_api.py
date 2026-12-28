"""Check the two calls over HTTP, independent of the WardLine client."""

import asyncio
import os
import re
from base64 import b64decode
from uuid import uuid4

import httpx2
import pytest
from pydantic import TypeAdapter

from wardline.wardbook_link import WardBook

# Decode the wire bytes as UTF-8 JSON, then check the contract independently.
_JSON = TypeAdapter(object)
QUESTION = "How do I send a study to another PACS?"
PNG = b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8A"
    "AQUBAScY42YAAAAASUVORK5CYII="
)
pytestmark = pytest.mark.anyio


@pytest.fixture
async def api(request):
    """Use a configured pair of servers or start both demo programs."""
    if os.getenv("AGENTS_URL"):
        url, token = os.environ["AGENTS_URL"], os.environ["AGENTS_TOKEN"]
    else:
        request.getfixturevalue("wardbook")
        url, token = request.getfixturevalue("practice"), "practice"
    book = WardBook(os.environ["WARDBOOK_URL"], os.environ["WARDBOOK_TOKEN"])
    profile = await book.confirm("Nile Crest Hospital", "Cairo", "PACS")
    assert profile
    fields = {
        "message_id": uuid4().hex,
        "chat_id": uuid4().hex,
        "product": "PACS",
        "version": profile.version or "",
        "account_id": profile.account_id,
        "name": "Mona Adel",
        "email": "mona.adel@nilecrest.example",
    }
    async with httpx2.AsyncClient(
        base_url=url, headers={"Authorization": f"Bearer {token}"}, timeout=120
    ) as client:
        yield client, fields, book


def reply(response):
    """Check optional images, the four required parts and their relationship to the reply kind."""
    assert response.status_code == 200
    data = _JSON.validate_json(response.content)
    assert isinstance(data, dict)
    assert set(data) - {"images"} == {"kind", "text", "sources", "ticket"}
    images = data.get("images", [])
    assert isinstance(images, list) and len(images) <= 10
    for encoded in images:
        assert isinstance(encoded, str)
        image = b64decode(encoded, validate=True)
        assert len(image) <= 10 * 1024**2
        assert image.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff"))
    assert data["kind"] in ("answer", "question", "ticket", "refusal")
    assert isinstance(data["text"], str) and data["text"].strip()
    if data["kind"] == "answer":
        assert isinstance(data["sources"], list) and data["sources"]
        for source in data["sources"]:
            assert isinstance(source, dict)
            assert set(source) == {"manual", "section", "page"}
            for key in ("manual", "section"):
                assert isinstance(source[key], str) and source[key].strip()
            assert type(source["page"]) is int and source["page"] > 0
    else:
        assert data["sources"] == []
    if data["kind"] == "ticket":
        assert isinstance(data["ticket"], str)
        assert re.fullmatch("[0-9]{8}", data["ticket"])
    else:
        assert data["ticket"] is None
    return data


async def ask(api, text=QUESTION, **kwargs):
    """Send one valid message."""
    client, fields, _ = api
    return reply(await client.post("/messages", data=dict(fields, text=text), **kwargs))


async def test_secret(api):
    """Require a correct bearer token for each operation."""
    client, fields, _ = api
    wrong = client.headers["Authorization"] + "wrong"
    client.headers.pop("Authorization")
    for path, extra in [
        ("/messages", {"text": QUESTION}),
        ("/ratings", {"helped": "yes", "ticket": "no"}),
    ]:
        for headers in [{}, {"Authorization": wrong}]:
            response = await client.post(path, data=fields | extra, headers=headers)
            assert response.status_code == 401


async def test_repeat(api):
    """Replay a completed answer."""
    first = await ask(api)
    assert await ask(api) == first


async def test_simultaneous(api):
    """Duplicates arriving together get identical complete replies."""
    first, second = await asyncio.gather(ask(api), ask(api))
    assert first == second


async def test_arabic(api):
    """Answer in the language of the question."""
    result = await ask(api, "كيف أرسل دراسة إلى نظام آخر؟")
    assert re.search("[ء-ي]", result["text"])


async def test_picture(api):
    """A screenshot can stand alone."""
    await ask(api, "", files={"screenshot": ("screenshot.png", PNG, "image/png")})


async def test_empty_version(api):
    """The product may not know its version."""
    api[1]["version"] = ""
    await ask(api)


async def rate(api, helped, ticket):
    """Rate the answer using its original message id."""
    client, fields, _ = api
    response = await client.post(
        "/ratings", data=dict(fields, helped=helped, ticket=ticket)
    )
    if ticket == "yes":
        data = reply(response)
        assert data["kind"] == "ticket"
        return data["ticket"]
    assert response.status_code == 204
    assert response.content == b""


async def test_yes(api):
    """A positive rating needs no body in return."""
    assert (await ask(api))["kind"] == "answer"
    await rate(api, "yes", "no")


async def open_ticket(api):
    """Follow a negative rating with a request for an engineer."""
    assert (await ask(api))["kind"] == "answer"
    await rate(api, "no", "no")
    return await rate(api, "no", "yes")


async def test_repeat_ticket(api):
    """Both requests must refer to one known WardBook ticket."""
    number = await open_ticket(api)
    assert await rate(api, "no", "yes") == number
    assert await api[2].ticket_status(number)


async def test_after_ticket(api):
    """A new message in a ticketed chat gets the same ticket."""
    number = await open_ticket(api)
    api[1]["message_id"] = uuid4().hex
    assert (await ask(api))["ticket"] == number


async def test_invalid(api):
    """Reject missing chat ids and blank messages."""
    client, fields, _ = api
    missing = dict(fields, text=QUESTION)
    del missing["chat_id"]
    for data in [missing, dict(fields, text=""), dict(fields, text="   ")]:
        assert (await client.post("/messages", data=data)).status_code == 422
