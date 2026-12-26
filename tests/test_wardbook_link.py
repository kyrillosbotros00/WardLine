"""Read customer profiles and tickets through WardBook's real MCP endpoint."""

import asyncio
import logging
import os
import socket
from datetime import date

import pytest
import uvicorn
from sqlalchemy import select
from wardbook.models import Account
from wardbook.records import add_asset, change_version, remove_asset, save_account

from wardline.wardbook_link import WardBook, WardBookDown

pytestmark = pytest.mark.anyio
NILE = "Nile Crest Hospital"


@pytest.fixture
def link(wardbook):
    """Connect only to the test server."""
    return WardBook(os.environ["WARDBOOK_URL"], os.environ["WARDBOOK_TOKEN"])


async def test_places(link):
    """Group products under their own branch and customer."""
    places = await link.places()
    assert len(places) == 6
    assert set(places[NILE]) == {"Cairo", "Dubai"}
    assert set(places[NILE]["Cairo"]) == {"PACS", "RIS"}
    assert set(places["Cedarfall General"]["Main"]) == {"PACS", "RIS", "ERP"}


@pytest.mark.parametrize(
    ("customer", "branch", "site", "name", "version"),
    [
        (NILE, "Cairo", "Cairo", NILE, "5.0.3.1123"),
        (" nile  crest HOSPITAL", " CAIRO ", "Cairo", NILE, "5.0.3.1123"),
        ("Harborlight Clinic", "Beirut", "Beirut", "Harborlight Clinic", None),
    ],
)
async def test_confirm(link, wardbook, customer, branch, site, name, version):
    """Return the account id and stored spelling even without a version."""
    with wardbook() as db:
        expected = db.scalar(select(Account.Id).where(Account.Site == site))
    profile = await link.confirm(customer, branch, "PACS")
    assert profile.account_id == expected
    assert (profile.customer, profile.branch, profile.version) == (name, site, version)


@pytest.mark.parametrize(
    ("customer", "branch", "product"),
    [
        (NILE, "Cairo", "ERP"),
        ("Nowhere", "Cairo", "PACS"),
        ("", "Cairo", "PACS"),
        (NILE, "   ", "PACS"),
        (NILE, "Cairo", ""),
        ("Nile Crest Hosp.", "Cairo", "PACS"),
        pytest.param("x" * 10_000, "Cairo", "PACS", id="long-customer"),
        ("x' OR Name != '", "Cairo", "PACS"),
        (NILE, "Cairo", "ERP' OR Product__c='PACS"),
    ],
)
async def test_no_match(link, customer, branch, product):
    """Require all three values to match literally."""
    assert await link.confirm(customer, branch, product) is None


@pytest.mark.parametrize(
    ("name", "lookup", "different"),
    [
        ("École St. John's", "ÉCOLE ST. JOHN'S", "Ecole St. John's"),
        ("مستشفى الأرز", "مستشفى  الأرز", "مستشفى الارز"),
    ],
)
async def test_saved_names(link, wardbook, name, lookup, different):
    """Preserve accents, Arabic, backslashes and apostrophes."""
    with wardbook.begin() as db:
        account = save_account(
            db,
            {
                "Name": name,
                "Site": r"East\St. Mary's",
                "BillingCountry": "Egypt",
                "ContractEndDate__c": date(2020, 1, 1),
            },
        )
        add_asset(db, account, "RIS", None)
        expected = account.Id
    profile = await link.confirm(lookup, r"East\St.  Mary's", "RIS")
    assert profile.account_id == expected
    assert profile.customer == name
    assert await link.confirm(different, profile.branch, "RIS") is None


async def test_current(link, wardbook):
    """Follow a renamed branch by id until the product is removed."""
    original = await link.confirm(NILE, "Cairo", "PACS")
    assert await link.confirm(NILE, "Cairo", "PACS") == original
    with wardbook.begin() as db:
        account = db.get(Account, original.account_id)
        save_account(
            db,
            {
                "Name": NILE,
                "Site": "New Cairo",
                "BillingCountry": "Egypt",
                "ContractEndDate__c": account.ContractEndDate__c,
            },
            account,
        )
        pacs = next(asset for asset in account.assets if asset.Product__c == "PACS")
        change_version(db, pacs, "5.1.0.2")
    assert await link.confirm(NILE, "Cairo", "PACS") is None
    current = await link.current(original.account_id, "PACS")
    assert await link.confirm(NILE, "New Cairo", "PACS") == current
    assert (current.customer, current.branch, current.version) == (
        NILE,
        "New Cairo",
        "5.1.0.2",
    )
    with wardbook.begin() as db:
        remove_asset(db, db.merge(pacs))
    assert await link.current(original.account_id, "PACS") is None


async def test_ticket_status(link):
    """Keep leading zeros and distinguish a missing ticket from each status."""
    assert await link.ticket_status("00001001") == "Open"
    assert await link.ticket_status("00001002") == "In progress"
    assert await link.ticket_status("00001003") == "Closed"
    assert await link.ticket_status("00009999") is None


async def test_invalid_identifiers(wardbook):
    """A rejected token would expose any unnecessary round trip."""
    link = WardBook(os.environ["WARDBOOK_URL"], "invalid")
    for number in ("abc", "1234567", "123456789", "٠٠٠٠١٠٠١"):
        assert await link.ticket_status(number) is None
    for account_id in ("", "a" * 17, "1" * 19, "_" * 18, "é" * 18):
        assert await link.current(account_id, "PACS") is None


async def test_error_reply(link):
    """WardBook returns a tool error for queries over 16384 characters."""
    with pytest.raises(WardBookDown):
        await link.confirm("x" * 16384, "Cairo", "PACS")


@pytest.mark.parametrize("failure", ["unauthorized", "stopped", "silent"])
async def test_unavailable(wardbook, failure, caplog, monkeypatch):
    """Bound the wait and keep credentials and customer data out of logs."""
    token = os.environ["WARDBOOK_TOKEN"]
    with socket.socket() as sock:
        if failure == "unauthorized":
            token = "wrong-token"
        else:
            sock.bind(("127.0.0.1", 0))
            if failure == "silent":
                sock.listen()
            monkeypatch.setenv(
                "WARDBOOK_URL", f"http://127.0.0.1:{sock.getsockname()[1]}"
            )
        link = WardBook(os.environ["WARDBOOK_URL"], token, timeout=1)
        async with asyncio.timeout(2):
            with pytest.raises(WardBookDown):
                await link.confirm(NILE, "Cairo", "PACS")
    assert caplog.records
    assert token not in caplog.text
    assert NILE not in caplog.text
    assert "Cairo" not in caplog.text


@pytest.mark.parametrize("malformed", [False, True], ids=["lookup", "invalid-header"])
async def test_private_logs(wardbook, caplog, malformed):
    """Keep requests private after Uvicorn configures logging at startup."""
    token = os.environ["WARDBOOK_TOKEN"]
    with (
        caplog.at_level(logging.DEBUG),
        caplog.at_level(logging.NOTSET, logger="mcp"),
        caplog.at_level(logging.NOTSET, logger="httpcore2"),
    ):
        link = WardBook(
            os.environ["WARDBOOK_URL"], token + "\n" if malformed else token
        )
        uvicorn.Config(lambda: None)
        logging.getLogger(__name__).debug("capture active")
        if malformed:
            with pytest.raises(WardBookDown):
                await link.confirm(NILE, "Cairo", "PACS")
        else:
            assert await link.confirm(NILE, "Cairo", "PACS") is not None

    assert "capture active" in caplog.text
    exposed = {
        label
        for label, value in [
            ("customer", NILE),
            ("branch", "Cairo"),
            ("query", "SELECT AccountId"),
            ("token", token),
        ]
        if value in caplog.text
    }
    caplog.clear()
    assert not exposed
