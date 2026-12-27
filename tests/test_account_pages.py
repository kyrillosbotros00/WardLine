"""Account pages against isolated demo servers and Chrome."""

import logging
import os
import sys
from types import SimpleNamespace

import httpx2
import pytest
import uvicorn
from playwright.async_api import expect
from sqlalchemy import select
from wardbook.models import Account, Asset
from wardbook.records import change_version, remove_asset, save_account

from wardline.main import main
from wardline.models import Person

pytestmark = pytest.mark.anyio
NILE = "Nile Crest Hospital"
MONA = {
    "name": "Mona Adel",
    "email": "mona@nile.example",
    "password": "practice",
    "customer": NILE,
    "branch": "Cairo",
    "product": "PACS",
}
DOWN = "Signing up isn't possible right now. Try again later."


@pytest.mark.parametrize("missing", ["AGENTS_TOKEN", "WARDBOOK_TOKEN"])
def test_missing_secret(monkeypatch, capsys, missing, database):
    """Fail before opening a listening socket."""
    monkeypatch.setenv("AGENTS_TOKEN", "practice")
    monkeypatch.setenv("WARDBOOK_TOKEN", "demo")
    monkeypatch.delenv(missing)
    monkeypatch.setattr(sys, "argv", ["wardline", "serve"])
    with pytest.raises(SystemExit):
        main()
    assert missing in capsys.readouterr().err
    assert not database.exists()


def test_serve_defaults(monkeypatch, database, wardbook):
    """Inspect omitted settings without opening a database or either default port."""
    settings = {"WARDBOOK_TOKEN": "demo", "AGENTS_TOKEN": "practice"}
    monkeypatch.setattr("wardline.main.os", SimpleNamespace(getenv=settings.get))
    monkeypatch.setattr(sys, "argv", ["wardline", "serve"])
    monkeypatch.setattr("wardline.main.WardBook", lambda url, token: url)
    monkeypatch.setattr("wardline.main.Agents", lambda url, token: url)
    monkeypatch.setattr("wardline.web.create_app", lambda *args: args)
    launch = {}
    monkeypatch.setattr("uvicorn.run", lambda app, **kw: launch.update(app=app, **kw))
    main()
    folder, book, agents = launch["app"]
    assert str(folder) == "data"
    assert book == "http://localhost:8001"
    assert agents == "http://localhost:8003"
    assert launch["host"] == "127.0.0.1"


def test_serve(monkeypatch, database, wardbook):
    """Build the configured app and verify the server launch without binding its port."""
    options = {}
    monkeypatch.setenv("WEB_CONCURRENCY", "4")
    monkeypatch.setenv("AGENTS_TOKEN", "practice")
    monkeypatch.setattr(sys, "argv", ["wardline", "serve", "--host", "localhost"])
    monkeypatch.setattr("uvicorn.run", lambda app, **kwargs: options.update(kwargs))
    main()
    assert database.exists()
    assert options["port"] == 8002
    assert options["host"] == "localhost"
    assert options["timeout_graceful_shutdown"] == 1
    assert options["access_log"] is False
    assert uvicorn.Config("unused", log_config=None, **options).workers == 1


async def signup(page, **changes):
    """Use the real dependent lists and submit the selected product."""
    values = MONA | changes
    assert (await page.goto("/sign-up")).ok
    for key in ("name", "email", "password"):
        await page.locator(f"[name={key}]").fill(values[key])
    for key in ("customer", "branch"):
        await page.locator(f"[name={key}]").select_option(values[key])
    await page.get_by_role("radio", name=values["product"]).check()
    async with page.expect_navigation():
        await page.get_by_role("button", name="Create account").click()


async def signin(page, **changes):
    """Submit credentials on the sign-in page."""
    values = MONA | changes
    await page.get_by_label("Work email").fill(values["email"])
    await page.get_by_label("Password").fill(values["password"])
    async with page.expect_navigation():
        await page.get_by_role("button", name="Sign in").click()


async def menu(page, action):
    """Choose an item under the signed-in name."""
    await page.locator("summary").click()
    await page.get_by_role("button", name=action).click()
    if action == "Sign out":
        await page.wait_for_url("**/sign-in")


async def test_protection(app):
    """Reject foreign and unsigned writes before reading even a large body."""

    async def unreadable():
        """Fail if the gate tries to consume submitted data."""
        raise AssertionError("read before approval")
        yield

    async with httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=app), base_url="http://test"
    ) as client:
        for path in ["/", "/sign-out", "/future"]:
            response = await client.get(path)
            assert response.headers.get("location") == "/sign-in"
        client.headers["Origin"] = "http://test"
        assert (await client.post("/sign-out", content=unreadable())).status_code == 303
        for headers in [{"Origin": "http://other"}, {"Sec-Fetch-Site": "same-site"}]:
            assert (
                await client.post("/sign-up", headers=headers, content=unreadable())
            ).status_code == 403
        assert (
            await client.post("/sign-up", data={"name": "x" * 65536})
        ).status_code == 413
        assert (await client.post("/sign-in", content=b"bad")).status_code == 415
        response = await client.post(
            "/sign-in",
            content=b"email=%ff&password=x",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        assert response.status_code == 400
        response = await client.get(
            "/sign-in", headers={"Cookie": "wardline_session=bad"}
        )
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["x-content-type-options"] == "nosniff"
        assert "frame-ancestors 'none'" in response.headers["content-security-policy"]


async def test_lists_and_text(page, wardbook):
    """Escape script delimiters and never offer another branch's products."""
    name = "</script><b>École"
    with wardbook.begin() as db:
        account = db.scalar(select(Account).where(Account.Site == "Perth"))
        save_account(
            db,
            {
                "Name": name,
                "Site": "Perth",
                "BillingCountry": "Australia",
                "ContractEndDate__c": account.ContractEndDate__c,
            },
            account,
        )
    assert (await page.goto("/sign-up")).ok
    assert name in await page.locator("[name=customer] option").all_text_contents()
    assert not await page.locator("b").count()
    assert "5.0.3.1123" not in await page.content()
    await page.get_by_label("Customer name").select_option(NILE)
    assert sorted(await page.locator("[name=branch] option").all_text_contents()) == [
        "Cairo",
        "Dubai",
    ]
    await page.get_by_label("Branch name").select_option("Dubai")
    await expect(page.get_by_role("radio")).to_have_count(2)
    await expect(page.get_by_label("PACS")).to_be_visible()
    await page.get_by_label("RIS").check()


async def test_pacs(page, wardline):
    """Limit focus to the menu, restore it after About and revoke every tab."""
    await page.goto("/")
    assert page.url == wardline + "/sign-in"
    await signup(page)
    for path in ["/sign-up", "/sign-in"]:
        await page.goto(path)
        assert page.url == wardline + "/"
    assert (await page.request.get("/docs")).status == 404
    body = await page.locator("body").inner_text()
    for value in ("PACS", "No study open", "Nile Crest Hospital, Cairo", "Mona Adel"):
        assert value in body
    assert "5.0.3.1123" not in body
    await tab_menu(page)
    for close in ["Close", "Escape"]:
        await menu(page, "About")
        dialog = page.get_by_role("dialog")
        for value in [
            "About PACS",
            "Picture archiving and communication system",
            "5.0.3.1123",
            NILE,
            "Cairo",
        ]:
            await expect(dialog).to_contain_text(value)
        if close == "Escape":
            await page.keyboard.press(close)
        else:
            await dialog.get_by_text(close).click()
        await expect(page.locator("summary")).to_be_focused()
    await page.set_viewport_size({"width": 390, "height": 800})
    assert NILE not in await page.locator("header").inner_text()
    other = await page.context.new_page()
    await other.goto("/")
    cookies = await page.context.cookies()
    assert cookies[0]["name"] == "wardline_session" and cookies[0]["httpOnly"]
    await menu(page, "Sign out")
    await page.context.add_cookies(cookies)
    await other.reload()
    assert other.url == wardline + "/sign-in"


async def tab_menu(page):
    """No decorative control is keyboard reachable."""
    await page.keyboard.press("Tab")
    await expect(page.locator("summary")).to_be_focused()
    await page.keyboard.press("Tab")
    assert await page.evaluate("document.activeElement === document.body")


@pytest.mark.parametrize(
    "customer,branch,version",
    [
        ("Harborlight Clinic", "Beirut", "Not known"),
        ("Old Quay Radiology", "Perth", "5.0.1.900"),
    ],
)
async def test_optional_contract_version(page, customer, branch, version):
    """Allow expired contracts and show a fallback for absent versions."""
    await signup(page, customer=customer, branch=branch)
    await menu(page, "About")
    await expect(page.get_by_role("dialog")).to_contain_text(version)


async def test_correction(page):
    """Keep all non-secret fields and allow correction."""
    await signup(
        page,
        customer="Cedarfall General",
        branch="Main",
        product="RIS",
        password="1234567",
    )
    await expect(page.get_by_role("alert")).to_have_text("Use at least 8 characters.")
    await expect(page.get_by_label("Password")).to_have_value("")
    await expect(page.get_by_label("Full name")).to_have_value("Mona Adel")
    await expect(page.get_by_label("Work email")).to_have_value(MONA["email"])
    await expect(page.get_by_label("Customer name")).to_have_value("Cedarfall General")
    await expect(page.get_by_label("Branch name")).to_have_value("Main")
    await expect(page.get_by_label("RIS")).to_be_checked()


async def test_refused(page, wardline, sessions):
    """Foreign forms and fabricated products cannot create a person."""
    response = await page.request.post(
        "/sign-up", form=MONA, headers={"Origin": os.environ["WARDBOOK_URL"]}
    )
    assert response.status == 403
    response = await page.request.post(
        "/sign-up", form=dict(MONA, product="ERP"), headers={"Origin": wardline}
    )
    assert "WardBook doesn't have this product for this branch. Choose again." in (
        await response.text()
    ).replace("&#39;", "'")
    with sessions() as db:
        assert db.scalar(select(Person)) is None


async def test_outage(page, stop_book):
    """Retain submitted selections, block sign-up, and use stored sign-in details."""
    await signup(page)
    await menu(page, "Sign out")
    await page.goto("/sign-up")
    await page.get_by_label("Full name").fill("منى")
    await page.get_by_label("Work email").fill("new@example.org")
    await page.get_by_label("Password").fill("practice")
    await page.get_by_label("Customer name").select_option(NILE)
    await page.get_by_label("Branch name").select_option("Dubai")
    await page.get_by_label("RIS").check()
    stop_book.close()
    await page.get_by_text("Create account", exact=True).click()
    await expect(page.get_by_role("alert")).to_have_text(DOWN)
    await expect(page.get_by_label("Full name")).to_have_value("منى")
    await expect(page.get_by_label("Work email")).to_have_value("new@example.org")
    await expect(page.get_by_label("Password")).to_have_value("")
    await expect(page.locator("option")).to_have_text([NILE, "Dubai"])
    await expect(page.get_by_role("radio")).to_have_count(1)
    await expect(page.get_by_label("RIS")).to_be_checked()
    await page.goto("/sign-up")
    await expect(page.get_by_role("alert")).to_have_text(DOWN)
    await page.get_by_text("Sign in").click()
    await signin(page)
    await expect(page.locator("header")).to_contain_text("Nile Crest Hospital, Cairo")
    await menu(page, "About")
    await expect(page.get_by_role("dialog")).to_contain_text("5.0.3.1123")


async def test_refresh(page, wardbook, wardline):
    """Refresh only valid logins and refuse a removed product."""
    await signup(page)
    await menu(page, "Sign out")
    for change in [{"password": "wrong"}, {"email": "other@example.org"}]:
        await signin(page, **change)
        await expect(page.get_by_role("alert")).to_have_text(
            "The email or password is wrong."
        )
        await expect(page.get_by_label("Password")).to_have_value("")
    with wardbook.begin() as db:
        account = db.scalar(select(Account).where(Account.Site == "Cairo"))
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
        pacs = next(item for item in account.assets if item.Product__c == "PACS")
        change_version(db, pacs, "5.1.0.2")
    await signin(page)
    await expect(page.locator("header")).to_contain_text(
        "Nile Crest Hospital, New Cairo"
    )
    await menu(page, "About")
    await expect(page.get_by_role("dialog")).to_contain_text("5.1.0.2")
    await page.keyboard.press("Escape")
    await menu(page, "Sign out")
    with wardbook.begin() as db:
        remove_asset(db, db.merge(pacs))
    await signin(page)
    await expect(page.get_by_role("alert")).to_have_text(
        "WardBook no longer has this product for your branch."
    )
    await page.goto("/")
    assert page.url == wardline + "/sign-in"


@pytest.mark.parametrize("product,selected", [("RIS", "Worklist"), ("ERP", "Invoices")])
async def test_office(page, product, selected):
    """Show a light, noninteractive list with a usable menu even for long names."""
    await signup(
        page,
        customer="Cedarfall General",
        branch="Main",
        product=product,
        name="م" * 80,
    )
    await menu(page, "Sign out")
    await signin(page)
    await page.reload()
    await tab_menu(page)
    await expect(page.locator("header")).to_have_css(
        "background-color", "rgb(246, 146, 30)"
    )
    await expect(page.locator("ul")).to_have_css(
        "background-color", "rgb(233, 233, 233)"
    )
    await expect(page.locator("ul")).to_have_attribute("aria-hidden", "true")
    await expect(page.locator("li.on")).to_have_text(selected)
    await expect(page.locator("table")).to_contain_text("No records to view.")
    await page.set_viewport_size({"width": 390, "height": 800})
    assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    await menu(page, "About")
    await expect(page.get_by_role("dialog")).to_contain_text("About " + product)


async def test_two_sessions(page, book_password):
    """The two localhost cookies coexist through reloads."""
    await signup(page)
    url = os.environ["WARDBOOK_URL"]
    response = await page.request.post(
        url + "/sign-in",
        headers={"Origin": url},
        form={"username": "manager", "password": book_password},
        max_redirects=0,
    )
    assert response.status == 303
    assert response.headers["location"] == "/tickets"
    book = await page.context.new_page()
    await book.goto(url + "/tickets")
    await book.reload()
    assert book.url == url + "/tickets"
    await page.reload()
    await expect(page.locator("summary")).to_have_text("Mona Adel")


async def test_empty(page, wardbook):
    """Explain why no account can be created without installations."""
    with wardbook.begin() as db:
        for asset in db.scalars(select(Asset)).all():
            remove_asset(db, asset)
    assert (await page.goto("/sign-up")).ok
    await expect(page.get_by_role("alert")).to_have_text(
        "WardBook has no customer with a product yet. Add one there first."
    )


async def test_private_logs(app, caplog, capfd):
    """Exercise actual HTTP logging after Uvicorn configures loggers."""
    from conftest import serving

    with (
        serving(app, access_log=False, log_level="trace") as url,
        caplog.at_level(logging.DEBUG),
        caplog.at_level(logging.DEBUG, logger="sqlalchemy.engine.Engine"),
    ):
        logging.getLogger(__name__).debug("capture active")
        async with httpx2.AsyncClient(base_url=url, headers={"Origin": url}) as client:
            assert (await client.post("/sign-up", data=MONA)).status_code == 303
            assert (await client.get("/")).status_code == 200
            await client.post("/sign-out")
            assert (await client.post("/sign-in", data=MONA)).status_code == 303
    captured = capfd.readouterr()
    logs = caplog.text + captured.out + captured.err
    assert "capture active" in logs
    private = [
        MONA["name"],
        MONA["email"],
        MONA["password"],
        os.environ["WARDBOOK_TOKEN"],
    ]
    leaked = [i for i, value in enumerate(private) if value in logs]
    caplog.clear()
    assert not leaked


@pytest.mark.parametrize("removed", ["product", "branch", "customer"])
async def test_changed_installation(page, wardbook, removed):
    """Never silently switch products when an installation disappears mid-form."""
    await signup(page, password="short")
    await expect(page.get_by_role("alert")).to_have_text("Use at least 8 characters.")
    await page.get_by_label("Password").fill("practice")
    with wardbook.begin() as db:
        accounts = select(Account).where(Account.Name == NILE)
        if removed != "customer":
            accounts = accounts.where(Account.Site == "Cairo")
        for account in db.scalars(accounts).all():
            for asset in list(account.assets):
                if removed != "product" or asset.Product__c == "PACS":
                    remove_asset(db, asset)
    async with page.expect_navigation():
        await page.get_by_role("button", name="Create account").click()
    await expect(page.get_by_role("alert")).to_have_text(
        "WardBook doesn't have this product for this branch. Choose again."
    )
    submit = page.get_by_role("button", name="Create account")
    if removed == "product":
        assert not await page.get_by_label("RIS").is_checked()
    await expect(page.get_by_label("PACS")).to_be_disabled()
    assert await submit.is_disabled()
    await page.get_by_label("Password").fill("practice")
    await page.get_by_label("Password").press("Enter")
    await submit.evaluate("button => button.click()")
    await expect(page.get_by_label("Password")).to_have_value("practice")
    await expect(page.get_by_label("Customer name")).to_have_value(NILE)
    await expect(page.get_by_label("Branch name")).to_have_value("Cairo")
    await expect(page.get_by_label("PACS")).to_be_checked()
    if removed == "customer":
        await page.get_by_label("Customer name").select_option("Cedarfall General")
    elif removed == "branch":
        await page.get_by_label("Branch name").select_option("Dubai")
    else:
        await page.get_by_label("RIS").check()
    await expect(submit).to_be_enabled()
    await submit.click()
    await expect(page.locator("summary")).to_have_text("Mona Adel")


async def test_last_installation_removed(page, wardbook):
    """An empty catalog must not restore a removed installation as available."""
    await signup(page, password="short")
    with wardbook.begin() as db:
        for asset in db.scalars(select(Asset)).all():
            remove_asset(db, asset)
    async with page.expect_navigation():
        await page.get_by_role("button", name="Create account").click()
    await expect(page.get_by_role("alert")).to_have_text(
        "WardBook has no customer with a product yet. Add one there first."
    )
    assert await page.get_by_label("PACS").is_disabled()
    assert await page.get_by_role("button", name="Create account").is_disabled()


async def test_before_lists(page):
    """The submit button stays unavailable until the choices are populated."""
    await page.route("**/signup.js", lambda route: route.abort(), times=1)
    await page.goto("/sign-up")
    assert await page.get_by_role("button", name="Create account").is_disabled()


async def test_missing_choices(page):
    """Even a direct submission before setup cannot silently choose an installation."""
    await page.route("**/signup.js", lambda route: route.abort(), times=1)
    await page.goto("/sign-up")
    async with page.expect_navigation():
        await page.locator("form").evaluate("form => form.submit()")
    assert await page.get_by_label("Customer name").input_value() == ""
    assert await page.get_by_label("Branch name").input_value() == ""
    assert not await page.locator("input:checked").count()
    submit = page.get_by_role("button", name="Create account")
    await expect(submit).to_be_disabled()
    await page.get_by_label("Customer name").select_option(NILE)
    await expect(submit).to_be_enabled()


@pytest.mark.parametrize("name", ["", "مé" * 5000], ids=["empty", "long"])
async def test_invalid_full_name(page, name):
    """Keep a rejected name editable without returning the password."""
    await signup(page, name=name)
    await expect(page.get_by_role("alert")).to_have_text(
        "Enter your full name, up to 80 characters."
    )
    await expect(page.get_by_label("Full name")).to_have_value(name)
    await expect(page.get_by_label("Password")).to_have_value("")


async def test_repeat_registration(page):
    """A repeated email cannot replace the original name, password or product."""
    name = "منى <b>Élodie</b>"
    email = "élodie@example.org"
    await signup(page, name=name, email=email)
    await menu(page, "Sign out")
    await signup(page, email=email.upper(), password="different", product="RIS")
    await expect(page.get_by_role("alert")).to_have_text(
        "This email already has an account."
    )
    await expect(page.get_by_label("Work email")).to_have_value(email.upper())
    await expect(page.get_by_label("Password")).to_have_value("")
    await expect(page.get_by_label("RIS")).to_be_checked()
    await page.get_by_role("link", name="Sign in").click()
    await signin(page, email=email)
    await expect(page.locator("summary")).to_have_text(name)
    await expect(page.locator("header strong")).to_have_text("PACS")


async def test_cross_origin_signup(page, wardline, sessions):
    """Submit a real browser form from another port on the same host."""
    source = os.environ["WARDBOOK_URL"] + "/example-form"
    fields = "".join(
        f'<input name="{key}" value="{value}">' for key, value in MONA.items()
    )
    form = f'<form method="post" action="{wardline}/sign-up">{fields}<button>Go</button></form>'
    await page.route(
        source, lambda route: route.fulfill(body=form, content_type="text/html")
    )
    await page.goto(source)
    async with page.expect_response(wardline + "/sign-up") as response:
        await page.get_by_role("button", name="Go").click()
    assert (await response.value).status == 403
    with sessions() as db:
        assert db.scalar(select(Person)) is None
