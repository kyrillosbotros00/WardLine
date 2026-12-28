"""Account and product pages with server-side sessions adapted from WardBook."""

import asyncio
import logging
import re
import secrets
from asyncio import Semaphore
from contextlib import asynccontextmanager
from hashlib import sha256
from pathlib import Path
from time import monotonic
from typing import Annotated
from urllib.parse import parse_qsl

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from fastapi.sse import EventSourceResponse, ServerSentEvent
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from itsdangerous import BadData, URLSafeTimedSerializer
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.middleware.body_limit import RequestBodyLimitMiddleware
from starlette.middleware.exceptions import ExceptionMiddleware

from wardline.access import FieldError, add_person, check_password
from wardline.agents_link import Agents
from wardline.chat import Chats, NotFound, Refused, Update
from wardline.models import Person, open_database
from wardline.wardbook_link import WardBook, WardBookDown

HERE = Path(__file__).parent
templates = Jinja2Templates(directory=HERE / "templates")
pages = APIRouter()
COOKIE = "wardline_session"
PUBLIC = {"/sign-in", "/sign-up"}
DOWN = "Signing up isn't possible right now. Try again later."
EMPTY = "WardBook has no customer with a product yet. Add one there first."
MISSING = "WardBook doesn't have this product for this branch. Choose again."


def login_key(request):
    """Identify a signed browser session without accessing the database."""
    state = request.app.state
    cookie = request.cookies.get(COOKIE, "")
    if not cookie.isascii():
        return None
    try:
        nonce = state.signer.loads(cookie, max_age=state.lifetime)
    except BadData:
        return None
    return sha256(nonce.encode()).digest()


def identify(request):
    """Look up the current person for a live login."""
    state = request.app.state
    person_id, expires = state.logins.get(login_key(request), (None, 0))
    if expires > monotonic():
        with state.sessions() as db:
            return db.get(Person, person_id)
    return None


def login(request, person_id):
    """Issue an opaque cookie and retire expired sessions."""
    state = request.app.state
    now = monotonic()
    state.logins = {key: entry for key, entry in state.logins.items() if entry[1] > now}
    nonce = secrets.token_urlsafe()
    state.logins[sha256(nonce.encode()).digest()] = (person_id, now + state.lifetime)
    response = RedirectResponse("/", 303)
    response.set_cookie(
        COOKIE,
        state.signer.dumps(nonce),
        max_age=state.lifetime,
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
    )
    return response


def logout(request):
    """Revoke the login even if another browser has the cookie."""
    request.app.state.logins.pop(login_key(request), None)
    response = RedirectResponse("/sign-in", 303)
    if COOKIE in request.cookies:
        response.delete_cookie(COOKIE)
    return response


def foreign_write(request):
    """Require at least one same-origin signal and reject conflicting headers."""
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return False
    sites = request.headers.getlist("sec-fetch-site")
    origins = request.headers.getlist("origin")
    expected = f"{request.scope['scheme']}://{request.headers.get('host', '')}"
    if not sites and not origins:
        return True
    if sites and sites != ["same-origin"]:
        return True
    return bool(origins) and (
        len(origins) != 1 or origins[0].lower() != expected.lower()
    )


async def gate(request, call_next):
    """Check the origin and session before any route reads its body."""
    path = request.scope["path"]
    if foreign_write(request):
        return Response(status_code=403)
    if not path.startswith("/static/"):
        request.state.person = await run_in_threadpool(identify, request)
        if path in PUBLIC:
            if request.state.person:
                return RedirectResponse("/", 303)
        elif not request.state.person:
            if path == "/chat":
                return templates.TemplateResponse(
                    request, "signed_out.html", status_code=401
                )
            if re.fullmatch(r"/chat/messages/[^/]+/images/[^/]+", path):
                return logout(request)
            if path.startswith("/chat/"):
                return Response(status_code=401)
            return logout(request)
    return await call_next(request)


async def failure(request, error):
    """Keep submitted data out of error responses and tracebacks."""
    logging.getLogger("uvicorn.error").error("Unhandled %s", type(error).__name__)
    return Response(status_code=500)


@asynccontextmanager
async def lifespan(app):
    """Recover unfinished turns on startup and cancel pending calls on exit."""
    await app.state.chats.start()
    try:
        yield
    finally:
        await app.state.chats.stop()


def body_limits(app):
    """Allow a screenshot only on message and retry routes."""
    small = RequestBodyLimitMiddleware(app, max_body_size=64 * 1024)
    large = RequestBodyLimitMiddleware(app, max_body_size=11 * 1024**2)

    async def dispatch(scope, receive, send):
        """Select the limit before reading the first chunk."""
        upload = scope.get("method") == "POST" and re.fullmatch(
            r"/chat/messages(?:/[^/]+/again)?", scope["path"]
        )
        await (large if upload else small)(scope, receive, send)

    return dispatch


def create_app(folder: Path, wardbook: WardBook, agents: Agents, lifetime=12 * 3600):
    """Build one app with its own database, service links and live sessions."""
    app = FastAPI(openapi_url=None, lifespan=lifespan)
    app.state.sessions = open_database(folder / "wardline.db")
    app.state.wardbook = wardbook
    app.state.chats = Chats(app.state.sessions, agents)
    app.state.lifetime = lifetime
    app.state.signer = URLSafeTimedSerializer(secrets.token_bytes(32))
    app.state.logins = {}
    app.state.password_slots = Semaphore(2)

    @app.exception_handler(NotFound)
    async def missing(request, error):
        """Hide the distinction between absent and foreign conversations."""
        return Response(status_code=404)

    @app.exception_handler(Refused)
    async def refused(request, error):
        """Return only the engine's explanation for the composer."""
        return Response(error.message, status_code=400, media_type="text/plain")

    @app.middleware("http")
    async def consume(request, call_next):
        """Apply the limit even when the route ignores its body."""
        await request.body()
        return await call_next(request)

    app.add_middleware(body_limits)
    app.middleware("http")(gate)
    app.add_middleware(ExceptionMiddleware, handlers={Exception: failure})

    @app.middleware("http")
    async def browser_policy(request, call_next):
        """Prevent caching, external resources and framing."""
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        chat = request.scope["path"] == "/chat"
        ancestors = "'self'" if chat else "'none'"
        response.headers["X-Frame-Options"] = "SAMEORIGIN" if chat else "DENY"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; img-src 'self' blob:; style-src 'self'; script-src 'self'; "
            "form-action 'self'; frame-src 'self'; connect-src 'self'; "
            f"frame-ancestors {ancestors}; base-uri 'none'"
        )
        return response

    app.include_router(pages)
    app.mount("/static", StaticFiles(directory=HERE / "static"))
    return app


async def read_form(request):
    """Decode only URL-encoded forms and reject invalid UTF-8 without replacement."""
    if (
        request.headers.get("content-type", "").split(";")[0]
        != "application/x-www-form-urlencoded"
    ):
        raise HTTPException(415)
    try:
        fields = parse_qsl(
            (await request.body()).decode(), keep_blank_values=True, errors="strict"
        )
    except UnicodeError:
        raise HTTPException(400) from None
    form = dict(fields)
    password = form.pop("password", "")
    return form, password


@pages.get("/sign-up")
async def sign_up(request: Request):
    """List only branches with installed products."""
    return await signup_form(request, {})


async def signup_form(request, form, field="", error=""):
    """Keep selections even when the lists are temporarily unavailable."""
    try:
        places = await request.app.state.wardbook.places()
        if not places:
            field, error = "product", EMPTY
    except WardBookDown:
        places = {}
        if not error:
            field, error = "product", DOWN
        if form:
            places = {
                form.get("customer", ""): {
                    form.get("branch", ""): [form.get("product", "")]
                }
            }
    return templates.TemplateResponse(
        request,
        "signup.html",
        {"places": places, "form": form, "field": field, "error": error},
    )


@pages.post("/sign-up")
async def register(request: Request):
    """Recheck the submitted installation before hashing or saving anything."""
    state = request.app.state
    form, password = await read_form(request)
    product = form.get("product", "").strip().upper()
    try:
        profile = await state.wardbook.confirm(
            form.get("customer", ""), form.get("branch", ""), product
        )
    except WardBookDown:
        return await signup_form(request, form, "product", DOWN)
    if not profile or product not in ("PACS", "RIS", "ERP"):
        return await signup_form(request, form, "product", MISSING)

    def save():
        """Commit before returning the new session's owner."""
        with state.sessions.begin() as db:
            return add_person(
                db,
                form.get("name", ""),
                form.get("email", ""),
                password,
                profile.account_id,
                profile.customer,
                profile.branch,
                product,
                profile.version,
            ).id

    try:
        async with state.password_slots:
            person_id = await run_in_threadpool(save)
    except FieldError as error:
        return await signup_form(request, form, error.field, error.message)
    return login(request, person_id)


@pages.get("/sign-in")
def sign_in(request: Request):
    """Show the email and password form."""
    return templates.TemplateResponse(request, "signin.html", {"form": {}})


@pages.post("/sign-in")
async def authenticate(request: Request):
    """Check credentials before asking WardBook for a current profile."""
    state = request.app.state
    form, password = await read_form(request)

    def verify():
        """Run password verification in a worker with its own session."""
        with state.sessions() as db:
            return check_password(db, form.get("email", ""), password)

    async with state.password_slots:
        person = await run_in_threadpool(verify)
    error = "The email or password is wrong."
    if person:
        try:
            profile = await state.wardbook.current(person.account_id, person.product)
        except WardBookDown:
            return login(request, person.id)
        if profile:
            person.customer = profile.customer
            person.branch = profile.branch
            person.version = profile.version
            person_id = person.id
            with state.sessions.begin() as db:
                db.add(person)
            return login(request, person_id)
        error = "WardBook no longer has this product for your branch."
    return templates.TemplateResponse(
        request, "signin.html", {"form": form, "error": error}, status_code=401
    )


@pages.post("/sign-out")
async def sign_out(request: Request):
    """Consume the size-limited body before revoking the session."""
    await request.body()
    return logout(request)


@pages.get("/")
def product(request: Request):
    """Display the signed-in person's one installed product."""
    return templates.TemplateResponse(
        request, "product.html", {"person": request.state.person}
    )


@pages.get("/chat")
async def chat_page(request: Request):
    """Open the latest conversation at the cursor of the rendered messages."""
    person = request.state.person
    chats = request.app.state.chats
    chat = await chats.latest(person.id)
    update = await chats.read(person.id, chat.id)
    status = None
    if update.chat.ticket:
        try:
            status = await request.app.state.wardbook.ticket_status(update.chat.ticket)
        except WardBookDown:
            pass
    return templates.TemplateResponse(
        request, "chat.html", {"person": person, "update": update, "status": status}
    )


@pages.post("/chat/new")
async def new_chat(request: Request):
    """Start with a clean composer even if the current chat is empty."""
    await request.app.state.chats.new(request.state.person.id)
    return RedirectResponse("/chat", 303)


async def message_fields(request):
    """Keep the optional file entirely in memory and discard its name."""
    if not await request.body():
        return {}, None
    if (
        not request.headers.get("content-type", "")
        .lower()
        .startswith("multipart/form-data")
    ):
        fields, _ = await read_form(request)
        return fields, None
    parser = MultiPartParser(
        request.headers, request.stream(), max_files=1, max_fields=3
    )
    parser.spool_max_size = 0
    try:
        form = await parser.parse()
    except MultiPartException, ValueError:
        raise HTTPException(400) from None
    try:
        fields = dict(form)
        image = fields.pop("screenshot", None)
        if any(not isinstance(value, str) for value in fields.values()):
            raise HTTPException(400)
        if image is not None and not isinstance(image, UploadFile):
            raise HTTPException(400)
        return fields, await image.read() if image else None
    finally:
        await form.close()


@pages.get("/chat/messages/{message_id}/images/{number}")
def reply_image(request: Request, message_id: str, number: str):
    """Open one full-size support image, even after the chat ends."""
    if not re.fullmatch(r"[1-9]|10", number):
        raise NotFound
    data = request.app.state.chats.image(
        request.state.person.id, message_id, int(number)
    )
    mime = "image/png" if data.startswith(b"\x89PNG") else "image/jpeg"
    return Response(data, media_type=mime)


@pages.post("/chat/messages")
async def send_message(request: Request):
    """Accept a turn before waiting for the agents."""
    fields, image = await message_fields(request)
    await request.app.state.chats.send(
        request.state.person.id,
        fields.get("chat_id", ""),
        fields.get("message_id", ""),
        fields.get("text", ""),
        image,
    )
    return Response(status_code=204)


@pages.post("/chat/messages/{message_id}/again")
async def retry(request: Request, message_id: str):
    """Resubmit the same saved turn."""
    fields, image = await message_fields(request)
    retry_id = fields.get("retry_id", "")
    if retry_id and not re.fullmatch("[0-9a-f]{32}", retry_id):
        raise HTTPException(400)
    await request.app.state.chats.send_again(
        request.state.person.id,
        message_id,
        image,
        retry_id=retry_id,
        change=fields.get("change"),
    )
    return Response(status_code=204)


@pages.post("/chat/messages/{answer_id}/rating")
async def rate(request: Request, answer_id: str):
    """Let the live event show the choice accepted across all tabs."""
    fields, _ = await read_form(request)
    await request.app.state.chats.rate(
        request.state.person.id, answer_id, fields.get("rating", "")
    )
    return Response(status_code=204)


@pages.post("/chat/messages/{answer_id}/ticket")
async def ticket(request: Request, answer_id: str):
    """Save a retryable escalation for an answer that did not help."""
    fields, _ = await read_form(request)
    await request.app.state.chats.request_ticket(
        request.state.person.id, answer_id, fields.get("message_id", "")
    )
    return Response(status_code=204)


async def subscription(request: Request, chat_id: str, after: str = "0"):
    """Check login, ownership and the SQLite cursor before sending headers."""
    if not request.state.person:
        raise HTTPException(401)
    cursor = request.headers.get("last-event-id", after)
    if not re.fullmatch("[0-9]{1,19}", cursor) or int(cursor) >= 2**63:
        raise HTTPException(400)
    return await request.app.state.chats.read(
        request.state.person.id, chat_id, int(cursor)
    )


@pages.get("/chat/events", response_class=EventSourceResponse)
async def events(request: Request, update: Annotated[Update, Depends(subscription)]):
    """Send one complete set of changed messages and recheck the session while idle."""
    state = request.app.state
    key = login_key(request)
    person_id = request.state.person.id
    template = templates.get_template("messages.html")
    yield ServerSentEvent(retry=1000)
    while state.logins.get(key, (None, 0))[1] > monotonic():
        if update.messages:
            yield ServerSentEvent(
                id=str(update.change),
                data=template.render(update=update, status="Open"),
            )
        try:
            async with asyncio.timeout(0.5):
                update = await state.chats.changes(
                    person_id, update.chat.id, update.change
                )
        except TimeoutError:
            update = update._replace(messages=[])
