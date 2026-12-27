"""Isolated storage for each test."""

import logging
import os
import secrets
import socket
from contextlib import ExitStack, contextmanager
from shutil import copyfile
from threading import Thread

import pytest
import uvicorn
from playwright.async_api import async_playwright
from wardbook.access import new_token
from wardbook.setup import load_demo
from wardbook.web import create_app

from wardline.models import open_database


@pytest.fixture
def database(tmp_path, monkeypatch):
    """Keep the database in a dedicated temporary data folder."""
    folder = tmp_path / "data"
    monkeypatch.setenv("WARDLINE_DATA", str(folder))
    return folder / "wardline.db"


@pytest.fixture
def sessions(database):
    """Create a fresh schema for each account test."""
    return open_database(database)


@pytest.fixture(scope="session")
def anyio_backend():
    """Run async tests with asyncio."""
    return "asyncio"


@pytest.fixture
def wardbook(tmp_path, monkeypatch, database, demo, stop_book):
    """Serve a private demo and expose its sessions for profile edits."""
    folder = tmp_path / "wardbook"
    folder.mkdir()
    monkeypatch.setenv("WARDBOOK_DATA", str(folder))
    monkeypatch.delenv("WARDBOOK_HOSTS", raising=False)
    copyfile(demo, folder / "wardbook.db")
    app = create_app(folder)
    with app.state.sessions.begin() as db:
        monkeypatch.setenv("WARDBOOK_TOKEN", new_token(db, "live-chat"))
    with stop_book:
        url = stop_book.enter_context(serving(app, access_log=False, log_config=None))
        monkeypatch.setenv("WARDBOOK_URL", url)
        yield app.state.sessions


@contextmanager
def serving(app, **options):
    """Serve an ASGI app on a free loopback port for the duration of a test."""
    with socket.socket() as sock, pytest.MonkeyPatch.context() as patch:
        if options.get("log_level"):
            # Uvicorn mutates handlers in place. Keep capture streams local.
            for name in ("uvicorn", "uvicorn.error", "uvicorn.access", "uvicorn.asgi"):
                logger = logging.getLogger(name)
                patch.setattr(logger, "handlers", logger.handlers.copy())
                patch.setattr(logger, "level", logger.level)
                patch.setattr(logger, "propagate", logger.propagate)
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        config = uvicorn.Config(app, **(options or {"log_config": None}))
        server = uvicorn.Server(config)
        thread = Thread(target=server.run, args=([sock],), daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{sock.getsockname()[1]}"
        finally:
            server.should_exit = True
            thread.join(15)
            assert not thread.is_alive()


@pytest.fixture
def practice(database):
    """Use a small delay so simultaneous calls overlap."""
    from wardline.practice import create_app

    with serving(create_app("practice", 0.05)) as url:
        yield url


@pytest.fixture(scope="session")
def book_password():
    """Give this run its own demo staff password."""
    return secrets.token_urlsafe()


@pytest.fixture(scope="session")
def demo(tmp_path_factory, book_password):
    """Copy a pristine demo to avoid rehashing ten staff passwords per test."""
    folder = tmp_path_factory.mktemp("demo")
    sessions = create_app(folder).state.sessions
    with sessions.begin() as db:
        load_demo(db, book_password)
    sessions.kw["bind"].dispose()
    return folder / "wardbook.db"


@pytest.fixture
def stop_book():
    """Let outage tests close their own server mid-request sequence."""
    return ExitStack()


@pytest.fixture
def app(database, wardbook):
    """Connect the pages to the private WardBook only."""

    from wardline.agents_link import Agents
    from wardline.wardbook_link import WardBook
    from wardline.web import create_app

    book = WardBook(os.environ["WARDBOOK_URL"], os.environ["WARDBOOK_TOKEN"])
    return create_app(
        database.parent, book, Agents("http://unused.invalid", "practice")
    )


@pytest.fixture
def wardline(app):
    """Serve the pages on an ephemeral loopback port."""
    with serving(app, access_log=False, log_config=None) as url:
        yield url


@pytest.fixture(scope="session")
async def browser(anyio_backend):
    """Share one Chrome process across the run."""
    async with async_playwright() as playwright:
        chrome = await playwright.chromium.launch(channel="chrome")
        yield chrome
        await chrome.close()


@pytest.fixture
async def page(browser, wardline):
    """Isolate each person's cookies and tabs."""
    context = await browser.new_context(base_url=wardline)
    try:
        yield await context.new_page()
    finally:
        await context.close()
