"""Send messages and ratings to support over HTTP."""

import asyncio
import logging
import re
from base64 import b64decode, b64encode
from typing import Annotated, Literal, Self, TypedDict

import httpx2
from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    PlainSerializer,
    PositiveInt,
    model_validator,
)

from wardline.models import Person

# HTTP/1.1 debug traces include rejected Authorization headers.
logging.getLogger("httpcore2.http11").addFilter(lambda record: False)

NonBlank = Annotated[str, Field(pattern=re.compile(r"\S"))]


MAX_IMAGE = 10 * 1024**2
IMAGE_HEADERS = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")


def _decode_image(value: str) -> bytes:
    """Accept only a standard Base64 PNG or JPEG within the decoded limit."""
    if not isinstance(value, str):
        raise ValueError("Expected Base64 text")  # noqa: TRY004 - Pydantic validation error
    image = b64decode(value, validate=True)
    if len(image) > MAX_IMAGE or not image.startswith(IMAGE_HEADERS):
        raise ValueError("Invalid image")
    return image


ReplyImage = Annotated[
    bytes,
    BeforeValidator(_decode_image, json_schema_input_type=str),
    PlainSerializer(
        lambda image: b64encode(image).decode(), return_type=str, when_used="json"
    ),
]


class Source(TypedDict):
    """One manual page cited by an answer."""

    manual: NonBlank
    section: NonBlank
    page: PositiveInt


class Reply(BaseModel):
    """A complete reply ready to show in the chat."""

    model_config = ConfigDict(strict=True, extra="forbid")
    kind: Literal["answer", "question", "ticket", "refusal"]
    text: NonBlank
    sources: list[Source]
    ticket: Annotated[str, Field(pattern="^[0-9]{8}$")] | None

    images: list[ReplyImage] = Field(default_factory=list, max_length=10)

    @model_validator(mode="after")
    def check_parts(self) -> Self:
        """Require pages only for answers and a number only for tickets."""
        if bool(self.sources) != (self.kind == "answer"):
            raise ValueError("Invalid sources")
        if (self.ticket is not None) != (self.kind == "ticket"):
            raise ValueError("Invalid ticket")
        return self


class NotSent(Exception):
    """The call failed and may be repeated by the person."""

    def __init__(self, reason: str = "unreachable", seconds: int | None = None):
        """Keep only the reason and optional retry delay."""
        # Retry delays must fit SQLite signed integers.
        if seconds is not None and not 0 <= seconds < 2**63:
            reason, seconds = "unreachable", None
        super().__init__(reason)
        self.reason = reason
        self.seconds = seconds


def _fields(person: Person, chat_id: str, message_id: str) -> dict[str, str]:
    """Send the same profile with each call."""
    return {
        "chat_id": chat_id,
        "message_id": message_id,
        "account_id": person.account_id,
        "name": person.name,
        "email": person.email,
        "product": person.product,
        "version": person.version or "",
    }


class Agents:
    """Call the agents once per action with a deadline for the whole exchange."""

    def __init__(self, url: str, token: str, timeout: float = 120):
        """Use the agents' address and shared secret from settings."""
        self._url = url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {token}"}
        self._timeout = timeout

    async def _post(self, path, data, files=None) -> httpx2.Response:
        """Translate transport and service failures into chat states."""
        try:
            async with (
                asyncio.timeout(self._timeout),
                httpx2.AsyncClient(
                    headers=self._headers, timeout=self._timeout
                ) as http,
            ):
                response = await http.post(self._url + path, data=data, files=files)
            reason = {429: "limit", 503: "busy"}.get(response.status_code)
            delay = response.headers.get("Retry-After", "")
            if reason and re.fullmatch("[0-9]+", delay):
                raise NotSent(reason, int(delay))
            return response
        except httpx2.HTTPError, httpx2.InvalidURL, TimeoutError, ValueError:
            raise NotSent from None

    async def ask(
        self,
        person: Person,
        chat_id: str,
        message_id: str,
        text: str,
        screenshot: bytes | None = None,
    ) -> Reply:
        """Send text and optional image bytes, without the original filename."""
        files = None
        if screenshot is not None:
            name, mime = (
                ("screenshot.png", "image/png")
                if screenshot.startswith(b"\x89PNG")
                else ("screenshot.jpg", "image/jpeg")
            )
            files = {"screenshot": (name, screenshot, mime)}
        data = dict(_fields(person, chat_id, message_id), text=text)
        return _reply(await self._post("/messages", data, files))

    async def rate(
        self,
        person: Person,
        chat_id: str,
        message_id: str,
        helped: bool,
        ticket: bool = False,
    ) -> Reply | None:
        """Record feedback and return a ticket only when requested."""
        data = dict(
            _fields(person, chat_id, message_id),
            helped="yes" if helped else "no",
            ticket="yes" if ticket else "no",
        )
        response = await self._post("/ratings", data)
        if ticket:
            result = _reply(response)
            if result.kind == "ticket":
                return result
        elif response.status_code == 204 and not response.content:
            return None
        raise NotSent


def _reply(response: httpx2.Response) -> Reply:
    """Accept only a successful, complete JSON reply."""
    if response.status_code == 200:
        try:
            return Reply.model_validate_json(response.content)
        except ValueError:
            pass
    raise NotSent
