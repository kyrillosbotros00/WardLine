"""Isolated storage for each test."""

import secrets
import socket
from contextlib import contextmanager
from threading import Thread

import pytest
import uvicorn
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


@pytest.fixture
def anyio_backend():
    """Run async tests with asyncio."""
    return "asyncio"


@pytest.fixture
def wardbook(tmp_path, monkeypatch, database):
    """Serve a private demo and expose its sessions for profile edits."""
    folder = tmp_path / "wardbook"
    folder.mkdir()
    monkeypatch.setenv("WARDBOOK_DATA", str(folder))
    monkeypatch.delenv("WARDBOOK_HOSTS", raising=False)
    app = create_app(folder)
    with app.state.sessions.begin() as db:
        load_demo(db, secrets.token_urlsafe())
        monkeypatch.setenv("WARDBOOK_TOKEN", new_token(db, "live-chat"))
    with serving(app, access_log=False, log_config=None) as url:
        monkeypatch.setenv("WARDBOOK_URL", url)
        yield app.state.sessions


@contextmanager
def serving(app, **options):
    """Serve an ASGI app on a free loopback port for the duration of a test."""
    with socket.socket() as sock:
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
