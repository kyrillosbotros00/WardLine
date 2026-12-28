"""Fixed responses for trying the agents' API without real agents."""

import asyncio
import re
import secrets
from base64 import b64encode
from pathlib import Path
from typing import Annotated, Literal

from fastapi import (
    Depends,
    FastAPI,
    File,
    Form,
    HTTPException,
    Request,
    Response,
    UploadFile,
)
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.routing import APIRoute
from fastapi.security import HTTPBearer
from starlette.formparsers import MultiPartException, MultiPartParser

from wardline.agents_link import MAX_IMAGE, Reply

_bearer = HTTPBearer()
_ANSWER = "Practice reply. The real agents will answer from your manual.\n1. First step.\n2. Second step."
_ARABIC = "رد تجريبي. سيجيب المساعد الحقيقي من دليل الاستخدام.\n1. الخطوة الأولى.\n2. الخطوة الثانية."
_ERRORS = {
    401: {"description": "Missing or wrong secret."},
    422: {"description": "Missing or invalid field."},
    429: {
        "description": "Too many messages from this hospital. Retry-After gives the seconds."
    },
    503: {"description": "Too busy right now. Retry-After gives the seconds."},
}


class _MemoryRoute(APIRoute):
    """Parse uploads for these two routes without spilling screenshots to disk."""

    def get_route_handler(self):
        """Fill the request's form cache before FastAPI extracts the fields."""
        handle = super().get_route_handler()

        async def read_form(request: Request):
            """Authenticate before either parser can read the request body."""
            auth = await _bearer(request)
            if not secrets.compare_digest(
                auth.credentials.encode(), request.app.state.secret
            ):
                raise HTTPException(401, headers={"WWW-Authenticate": "Bearer"})

            if (
                request.headers.get("content-type", "")
                .lower()
                .startswith("multipart/form-data")
            ):
                parser = MultiPartParser(request.headers, request.stream(), max_files=1)
                parser.spool_max_size = 0
                try:
                    request._form = await parser.parse()
                except MultiPartException:
                    raise HTTPException(422) from None
            return await handle(request)

        return read_form


def _ticket(product: str, email: str) -> Reply:
    """Use the open demo ticket for every escalation."""
    return Reply(
        kind="ticket",
        sources=[],
        ticket="00001001",
        text=f"Practice reply. This needs an engineer. I've opened a ticket for the {product} team. They'll write to {email}.",
    )


def _answer(product: str, text: str) -> Reply:
    """Cite two practice pages without mentioning the version."""
    return Reply(
        kind="answer",
        ticket=None,
        images=[
            b64encode(
                Path(__file__).with_name(f"practice-{i}.png").read_bytes()
            ).decode()
            for i in (1, 2)
        ]
        if "picture" in text.casefold()
        else [],
        text=_ARABIC if re.search("[ء-ي]", text) else _ANSWER,
        sources=[
            {
                "manual": f"{product} manual",
                "section": f"{section} Practice section",
                "page": page,
            }
            for section, page in [("4.2", 31), ("4.3", 34)]
        ],
    )


class _Practice:
    """Keep pending and finished replies for this process only."""

    def __init__(self, delay: float):
        """Start with no chats or messages."""
        self.delay = delay
        self.replies: dict[str, asyncio.Task[Reply]] = {}
        self.tickets: dict[str, Reply] = {}
        self.refused: set[str] = set()

    async def message(self, mid, chat, product, email, text):
        """Share work across duplicates and forget unsuccessful attempts."""
        if mid not in self.replies:
            self.replies[mid] = asyncio.create_task(
                self._respond(mid, chat, product, email, text)
            )
        return await asyncio.shield(self.replies[mid])

    async def _respond(self, mid, chat, product, email, text):
        """Apply the first matching keyword in the design's order."""
        await asyncio.sleep(self.delay)
        if chat in self.tickets:
            return self.tickets[chat]
        words = text.casefold()
        if "unclear" in words:
            return Reply(
                kind="question",
                text="Practice reply. What exactly do you want to do?",
                sources=[],
                ticket=None,
            )
        if "problem" in words:
            self.tickets[chat] = _ticket(product, email)
            return self.tickets[chat]
        if "weather" in words:
            return Reply(
                kind="refusal",
                text="Practice reply. I can only help with your PACS, RIS and ERP products.",
                sources=[],
                ticket=None,
            )
        if mid not in self.refused and ("limit" in words or "busy" in words):
            self.refused.add(mid)
            del self.replies[mid]
            status, seconds = (429, "60") if "limit" in words else (503, "5")
            raise HTTPException(status, headers={"Retry-After": seconds})
        return _answer(product, text)


async def _profile(
    request: Request,
    message_id: str = Form(
        pattern="^[0-9a-f]{32}$",
        description="The person's message, 32 lowercase hexadecimal characters.",
    ),
    chat_id: str = Form(
        pattern="^[0-9a-f]{32}$",
        description="The chat it belongs to, in the same form.",
    ),
    product: Literal["PACS", "RIS", "ERP"] = Form(
        description="The product this person works with."
    ),
    version: str = Form(
        "", description="The version the product reports. Can be empty."
    ),
    account_id: str = Form(
        pattern="^[a-zA-Z0-9]{18}$", description="The customer's WardBook profile Id."
    ),
    name: str = Form(pattern=r"\S", max_length=80, description="The person's name."),
    email: str = Form(
        pattern=r"^[^@\s]+@[^@\s]+$", max_length=80, description="Their work email."
    ),
):
    """Check the seven shared fields and keep only those needed to reply."""
    if "version" not in await request.form():
        raise HTTPException(422)
    return message_id, chat_id, product, email


def create_app(secret: str, delay: float = 1) -> FastAPI:
    """Build a practice program with its own in-memory history."""
    practice = _Practice(delay)
    app = FastAPI(openapi_url=None, title="WardLine")
    app.state.secret = secret.encode()

    @app.get("/docs", include_in_schema=False)
    async def docs(request: Request):
        """Serve Swagger UI and its schema at the only open address."""
        if "schema" in request.query_params:
            return app.openapi()
        return get_swagger_ui_html(
            openapi_url="/docs?schema",
            title=app.title,
            swagger_favicon_url="data:,",
            swagger_ui_parameters={"validatorUrl": None},
        )

    app.router.route_class = _MemoryRoute

    # Keep the bearer scheme in Swagger. The route checks it before form parsing.
    @app.post(
        "/messages",
        dependencies=[Depends(_bearer)],
        responses=_ERRORS,
        response_description="An answer with sources, a question, a ticket or a refusal.",
    )
    async def send_a_message(
        request: Request,
        profile: Annotated[tuple, Depends(_profile)],
        text: str = Form(
            "",
            max_length=10000,
            description="What the person wrote. Empty for a screenshot alone.",
        ),
        screenshot: Annotated[
            UploadFile | None, File(description="One PNG or JPEG file, up to 10 MB.")
        ] = None,
    ) -> Reply:
        """Send text, a screenshot or both."""
        form = await request.form()
        if "text" not in form or (not text.strip() and screenshot is None):
            raise HTTPException(422)
        if screenshot is not None:
            if (
                screenshot.content_type not in ("image/png", "image/jpeg")
                or not 0 < screenshot.size <= MAX_IMAGE
            ):
                raise HTTPException(422)
            await screenshot.close()
        return await practice.message(*profile, text)

    @app.post(
        "/ratings",
        dependencies=[Depends(_bearer)],
        response_model=Reply,
        response_description="The ticket, if the person wants one.",
        responses={
            **_ERRORS,
            204: {"description": "A rating without a ticket. No text."},
        },
    )
    async def rate_an_answer(
        profile: Annotated[tuple, Depends(_profile)],
        helped: Literal["yes", "no"] = Form(description="Did this help?"),
        ticket: Literal["yes", "no"] = Form(
            description="Open a ticket for an engineer?"
        ),
    ):
        """Rate an answer using the original message id."""
        if helped == ticket == "yes":
            raise HTTPException(422)
        await asyncio.sleep(delay)
        if ticket == "no":
            return Response(status_code=204)
        _, chat, product, email = profile
        return practice.tickets.setdefault(chat, _ticket(product, email))

    # FastAPI strips nulls from inline examples, including the required ticket field.
    paths = app.openapi()["paths"]
    for path, example in [
        ("/messages", _answer("PACS", "")),
        ("/ratings", _ticket("PACS", "mona.adel@nilecrest.example")),
    ]:
        success = paths[path]["post"]["responses"]["200"]
        success["content"]["application/json"]["example"] = example.model_dump()
    return app
