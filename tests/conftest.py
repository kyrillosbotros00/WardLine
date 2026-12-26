"""Isolated storage for each test."""

import pytest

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
