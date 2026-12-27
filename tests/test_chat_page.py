"""Live chat through Chrome, the demo directory and the practice API."""

import asyncio
import json
import logging
from threading import Event
from time import monotonic

import httpx2
import pytest
from conftest import serving
from playwright.async_api import expect

from wardline.agents_link import Agents
from wardline.practice import create_app as practice_app
from wardline.web import create_app

pytestmark = pytest.mark.anyio
ACCOUNT = {
    "name": "Mona Adel",
    "email": "mona@nile.example",
    "password": "practice",
    "customer": "Nile Crest Hospital",
    "branch": "Cairo",
    "product": "PACS",
}


@pytest.fixture
def replies(app):
    """Hold real practice responses during checks that need a pending turn."""
    ready = Event()
    ready.set()
    practice = practice_app("practice", 0)

    @practice.middleware("http")
    async def pause(request, call_next):
        """Release replies independently of browser speed."""
        response = await call_next(request)
        await asyncio.to_thread(ready.wait)
        return response

    with serving(practice, access_log=False, log_config=None) as url:
        app.state.chats.agents = Agents(url, "practice")
        try:
            yield ready
        finally:
            ready.set()


@pytest.fixture
def wardline(app, replies):
    """Use the same shutdown limit as serve."""
    with serving(
        app, timeout_graceful_shutdown=1, access_log=False, log_config=None
    ) as url:
        yield url


async def register(page, url, **fields):
    """Sign up against the isolated directory."""
    response = await page.request.post(
        url + "/sign-up",
        form=ACCOUNT | fields,
        headers={"Origin": url},
        max_redirects=0,
    )
    assert response.status == 303


async def open_chat(page):
    """Choose the menu action and wait for the frame."""
    await page.locator("summary").click()
    button = page.get_by_role("button", name="Live chat")
    assert await button.is_enabled()
    await button.click()
    frame = page.frame_locator("iframe")
    await expect(frame.get_by_label("Message", exact=True)).to_be_focused()
    return frame


async def ask(frame, text):
    """Send with Enter."""
    box = frame.get_by_role("textbox")
    await box.fill(text)
    await box.press("Enter")


@pytest.mark.parametrize(
    "product,paper,mine",
    [
        ("PACS", "rgb(32, 32, 34)", "rgb(184, 92, 0)"),
        ("RIS", "rgb(255, 255, 255)", "rgb(46, 109, 164)"),
    ],
)
async def test_layout_and_replies(page, wardline, product, paper, mine):
    """Keep the product beside the chat on desktop and use its palette."""
    await register(page, wardline, product=product, branch="Dubai")
    await page.goto("/")
    assert not page.frames[1:]
    frame = await open_chat(page)
    await expect(frame.get_by_role("log")).to_contain_text(
        f"AI assistant for {product}"
    )
    await expect(frame.locator("main")).to_have_css("background-color", paper)
    area = await page.locator(".image, .work").bounding_box()
    pane = await page.locator("iframe").bounding_box()
    assert area["x"] + area["width"] <= pane["x"] < 1280
    await ask(frame, "How do I send a study?")
    await expect(frame.get_by_text("How do I send a study?")).to_have_css(
        "background-color", mine
    )
    await expect(frame.get_by_text("Practice reply. The real agents")).to_be_visible()
    await expect(frame.get_by_text("Source:")).to_have_text(
        [
            f"Source: {product} manual, 4.2 Practice section, page 31",
            f"Source: {product} manual, 4.3 Practice section, page 34",
        ]
    )
    await page.set_viewport_size({"width": 390, "height": 800})
    assert (await page.locator("iframe").bounding_box())["width"] == 390
    await ask(frame, "كيف أرسل الدراسة؟")
    await expect(frame.get_by_text("رد تجريبي")).to_have_css("direction", "rtl")


async def test_drafts_and_replies(page, wardline):
    """Preserve drafts on hide, clear them on New chat, and omit unrelated sources."""
    await register(page, wardline)
    await page.goto("/")
    frame = await open_chat(page)
    box = frame.get_by_role("textbox")
    await box.fill("half")
    await box.press("Shift+Enter")
    await expect(box).to_have_value("half\n")
    await frame.get_by_label("Close live chat").click()
    await expect(page.locator("iframe")).to_be_hidden()
    await open_chat(page)
    await expect(box).to_have_value("half\n")
    await ask(frame, "This is unclear")
    await expect(frame.get_by_text("What exactly do you want to do?")).to_be_visible()
    await ask(frame, "weather")
    await expect(frame.get_by_text("I can only help")).to_be_visible()
    await expect(frame.get_by_text("Source:")).to_have_count(0)
    await box.fill("half")
    await frame.get_by_text("New chat").click()
    await expect(box).to_have_value("")
    await expect(frame.get_by_role("log")).not_to_contain_text("weather")


async def test_pending(page, wardline, replies):
    """Reload a pending turn and type the next message without sending early."""
    replies.clear()
    await register(page, wardline)
    await page.goto("/")
    frame = await open_chat(page)
    await ask(frame, "How do I send a study?")
    typing = frame.get_by_text("Support is typing")
    await expect(typing).to_be_visible()
    await page.reload()
    assert not page.frames[1:]
    await open_chat(page)
    await expect(typing).to_be_visible()
    send = frame.get_by_label("Send", exact=True)
    await expect(send).to_be_disabled()
    await ask(frame, "weather")
    await expect(frame.get_by_role("textbox")).to_have_value("weather")
    await expect(frame.get_by_role("log")).not_to_contain_text("weather")
    replies.set()
    await expect(frame.get_by_text("The real agents")).to_have_count(1)
    await send.click()
    await expect(frame.get_by_text("I can only help")).to_be_visible()


async def test_two_tabs(page, wardline, replies):
    """Release both requests only once both tabs have submitted."""
    replies.clear()
    await register(page, wardline)
    other = await page.context.new_page()
    tabs = [page, other]
    await asyncio.gather(*(tab.goto("/") for tab in tabs))
    frames = await asyncio.gather(*(open_chat(tab) for tab in tabs))
    barrier = asyncio.Barrier(2)

    async def together(route):
        """Synchronize outgoing requests before either can update the page."""
        await barrier.wait()
        await route.continue_()

    await page.context.route("**/chat/messages", together)
    async with asyncio.timeout(10):
        await asyncio.gather(*(ask(frame, str(i)) for i, frame in enumerate(frames)))
        for frame in frames:
            await expect(frame.get_by_text("Support is typing")).to_be_visible()
    sent = await frames[0].locator(".me p").inner_text()
    loser = frames[1 - int(sent)]
    await expect(loser.get_by_text("Wait for the reply first.")).to_be_visible()
    await expect(loser.get_by_role("textbox")).to_have_value(str(1 - int(sent)))
    replies.set()
    for frame in frames:
        await expect(frame.get_by_text("The real agents")).to_have_count(1)
        await expect(frame.locator(".me p")).to_have_text([sent])


async def test_literal_log_and_validation(page, wardline):
    """Render pasted markup literally both live and on reload."""
    await register(page, wardline)
    await page.goto("/")
    frame = await open_chat(page)
    for text, reason in [
        ("   ", "Write a message or add a screenshot."),
        ("é" * 10001, "Write at most 10,000 characters."),
    ]:
        await ask(frame, text)
        await expect(frame.get_by_role("alert")).to_have_text(reason)
        await expect(frame.get_by_role("textbox")).to_have_value(text)
    log = "\n".join(["log", "", "    مرحبا", "<script>window.ran=1</script>"] * 50)
    await frame.get_by_role("textbox").fill("")
    await page.keyboard.insert_text(log)
    await frame.get_by_label("Send", exact=True).click()
    for reload in [False, True]:
        if reload:
            await page.reload()
            await open_chat(page)
        await expect(frame.get_by_text("رد تجريبي")).to_be_visible()
        bubble = frame.locator(".me p")
        assert await bubble.text_content() == log
        await expect(bubble).to_have_css("white-space", "pre-wrap")
        assert not await bubble.evaluate("el => window.ran || el.childElementCount")


@pytest.mark.parametrize("expired", [False, True])
async def test_logout(page, wardline, app, expired):
    """Navigate the whole window on expiry or revocation."""
    await register(page, wardline)
    await page.goto("/")
    async with page.expect_response("**/chat/events*"):
        await open_chat(page)
    if expired:
        # Start the two seconds only when the stream is open, even on a slow runner.
        (key,) = app.state.logins
        person_id, _ = app.state.logins[key]
        app.state.logins[key] = person_id, monotonic() + 2
    else:
        other = await page.context.new_page()
        await other.goto("/")
        await other.locator("summary").click()
        await other.get_by_text("Sign out").click()
    await expect(page).to_have_url(wardline + "/sign-in", timeout=5000)


async def test_signed_out_frame(page, wardline):
    """Give a stale product page a top-level way back to sign-in."""
    await register(page, wardline)
    await page.goto("/")
    await page.context.clear_cookies()
    await page.locator("summary").click()
    button = page.get_by_text("Live chat")
    assert await button.is_enabled()
    await button.click()
    frame = page.frame_locator("iframe")
    await expect(frame.get_by_text("You have been signed out.")).to_be_visible()
    await frame.get_by_role("link", name="Sign in").click()
    await expect(page).to_have_url(wardline + "/sign-in")


async def test_foreign_frame(page, wardline, practice):
    """A second loopback origin cannot embed even an authenticated chat."""
    await register(page, wardline)
    assert (await page.request.get("/chat")).status == 200
    await page.goto(practice + "/")
    await page.set_content(f'<iframe src="{wardline}/chat"></iframe>')
    assert len(page.frames) == 2
    assert page.frames[1].url.startswith("chrome-error://")


async def test_chat_access_and_limits(page, wardline):
    """Check ownership before streaming and enforce both body limits."""
    client = page.request
    headers = {"Origin": wardline}
    assert (await client.get("/chat/events")).status == 401
    assert (await client.post("/chat/messages", headers=headers)).status == 401
    await register(page, wardline)
    await page.goto("/chat")
    cid = await page.locator("main").get_attribute("data-chat")
    await client.post("/sign-out", headers=headers)
    await register(page, wardline, email="other@nile.example")
    assert (
        await client.get(f"/chat/events?chat_id={cid}&after=0", timeout=5000)
    ).status == 404
    fields = {"chat_id": cid, "message_id": "1" * 32, "text": "hello"}
    assert (
        await client.post("/chat/messages", form=fields, headers=headers)
    ).status == 404
    for path, size in [
        ("/chat/new", 65 * 1024),
        ("/chat/messages", 12 * 1024**2),
        ("/chat/messages/" + "1" * 32 + "/again", 12 * 1024**2),
    ]:
        assert (
            await client.post(path, data=b"x" * size, headers=headers)
        ).status == 413


async def test_restart(browser, app, replies, database):
    """Stop with a pending call and recover the saved message."""
    replies.clear()
    context = await browser.new_context()
    page = await context.new_page()
    try:
        with serving(
            app, timeout_graceful_shutdown=1, access_log=False, log_config=None
        ) as url:
            await register(page, url)
            await page.goto(url)
            frame = await open_chat(page)
            await ask(frame, "interrupted")
            await expect(frame.get_by_text("Support is typing")).to_be_visible()
            start = monotonic()
        assert monotonic() - start < 2

        restarted = create_app(
            database.parent,
            app.state.wardbook,
            app.state.chats.agents,
        )
        with serving(
            restarted, timeout_graceful_shutdown=1, access_log=False, log_config=None
        ) as url:
            await page.request.post(
                url + "/sign-in", form=ACCOUNT, headers={"Origin": url}
            )
            await page.goto(url)
            await open_chat(page)
            await expect(frame.get_by_text("interrupted")).to_be_visible()
            await expect(frame.get_by_text("No reply.")).to_be_visible()
            await expect(frame.get_by_label("Send", exact=True)).to_be_enabled()
            await page.close()
    finally:
        await context.close()


async def test_catch_up(page, wardline):
    """One event carries every change since the last browser event id."""
    await register(page, wardline)
    assert (await page.goto("/chat")).status == 200
    cid = await page.locator("main").get_attribute("data-chat")
    for i in (1, 2):
        await ask(page, f"unique {i}")
        await expect(page.get_by_text("The real agents")).to_have_count(i)
    (cookie,) = await page.context.cookies()
    async with httpx2.AsyncClient(
        base_url=wardline, cookies={cookie["name"]: cookie["value"]}
    ) as client:
        for last in ("0", "3"):
            async with client.stream(
                "GET",
                f"/chat/events?chat_id={cid}&after=0",
                headers={"Last-Event-ID": last},
            ) as response:
                lines = response.aiter_lines()
                assert await anext(lines) == "retry: 1000"
                assert await anext(lines) == ""
                event = {}
                async for line in lines:
                    if not line:
                        break
                    name, value = line.split(": ", 1)
                    event[name] = value
                assert event["id"] == "6"
                html = json.loads(event["data"])
                assert ("unique 1" in html) == (last == "0")
                assert "unique 2" in html and "The real agents" in html
    bad = await page.request.get(
        f"/chat/events?chat_id={cid}&after={'9' * 50}", timeout=5000
    )
    assert bad.status == 400


async def test_retry_upload(page, wardline, caplog):
    """Keep large uploads in memory, retry in place and reject malformed text."""
    await register(page, wardline)
    await page.goto("/chat")
    cid = await page.locator("main").get_attribute("data-chat")
    caplog.set_level(logging.DEBUG)
    mid = "b" * 32
    headers = {"Origin": wardline}
    image = {
        "name": "private.png",
        "mimeType": "image/png",
        "buffer": b"\x89PNG\r\n\x1a\n" + b"x" * 1048576,
    }
    response = await page.request.post(
        "/chat/messages",
        headers=headers,
        multipart={
            "chat_id": cid,
            "message_id": mid,
            "text": "busy private sample",
            "screenshot": image,
        },
    )
    assert response.status == 204
    await expect(page.get_by_text("Not sent. Support is busy.")).to_be_visible()
    response = await page.request.post(
        f"/chat/messages/{mid}/again", headers=headers, multipart={"screenshot": image}
    )
    assert response.status == 204
    await expect(page.get_by_text("The real agents")).to_be_visible()
    await expect(page.locator(".me p")).to_have_text(["busy private sample"])
    assert "private.png" not in await page.content()
    for value in (
        "private.png",
        "busy private sample",
        ACCOUNT["name"],
        ACCOUNT["email"],
    ):
        assert value not in caplog.text
    response = await page.request.post(
        "/chat/messages",
        headers=headers | {"Content-Type": "application/x-www-form-urlencoded"},
        data=b"text=%ff",
    )
    assert response.status == 400


async def test_new_chat_signed_out(page, wardline):
    """A stale cookie on New chat must not leave an empty frame."""
    await register(page, wardline)
    await page.goto("/")
    frame = await open_chat(page)
    await page.context.clear_cookies()
    await frame.get_by_text("New chat").click()
    await expect(page).to_have_url(wardline + "/sign-in")


async def test_repeated_long_messages(page, wardline):
    """Keep identical full-length turns distinct and readable on a phone."""
    await register(page, wardline)
    await page.set_viewport_size({"width": 390, "height": 800})
    await page.goto("/")
    frame = await open_chat(page)
    await ask(frame, "")
    await expect(frame.get_by_role("alert")).to_have_text(
        "Write a message or add a screenshot."
    )
    await expect(frame.locator(".said")).to_have_count(0)

    text = "éس📝a" * 2500
    for count in (1, 2):
        await expect(frame.get_by_label("Send", exact=True)).to_be_enabled()
        await ask(frame, text)
        await expect(frame.locator(".them p")).to_have_count(count)
        await expect(frame.get_by_role("textbox")).to_have_value("")
    await page.reload()
    await open_chat(page)
    assert await frame.locator(".me p").all_text_contents() == [text, text]
    await expect(frame.locator(".them p")).to_have_count(2)
    assert await frame.get_by_role("log").evaluate(
        "log => log.scrollWidth <= log.clientWidth"
    )


async def test_reply_while_hidden(page, wardline, replies):
    """Show a reply received behind the product without losing the next draft."""
    replies.clear()
    await register(page, wardline)
    await page.goto("/")
    frame = await open_chat(page)
    await ask(frame, "This is unclear")
    await expect(frame.get_by_text("Support is typing")).to_be_visible()
    box = frame.get_by_role("textbox")
    await expect(box).to_have_value("")
    await box.fill("Écran de contrôle")
    await frame.get_by_label("Close live chat").click()
    await expect(page.locator("iframe")).to_be_hidden()
    replies.set()
    await expect(frame.locator(".them p")).to_have_count(1)
    await open_chat(page)
    await expect(frame.get_by_text("What exactly do you want to do?")).to_be_visible()
    await expect(box).to_have_value("Écran de contrôle")
    await box.press("Enter")
    await expect(frame.locator(".me p")).to_have_text(
        ["This is unclear", "Écran de contrôle"]
    )
    await expect(frame.locator(".them p")).to_have_count(2)


@pytest.mark.parametrize(
    "arrival", ["before", "after", "reload", "retry", "edited", "offline", "draft"]
)
async def test_lost_response(page, wardline, arrival):
    """Drop the POST response independently of delivery and live confirmation."""
    await register(page, wardline)
    await page.goto("/")
    release = asyncio.Event()
    ids = []

    async def hold_stream(route):
        """Delay the first live connection until the browser has handled the loss."""
        await release.wait()
        await route.continue_()

    async def lose_first(route):
        """Either drop the request or discard a real successful response."""
        ids.append(route.request.post_data_json["message_id"])
        if len(ids) > 1:
            await route.continue_()
            return
        if arrival != "offline":
            response = await route.fetch()
            assert response.status == 204
        if arrival == "before":
            await release.wait()
        await route.abort()

    if arrival != "before":
        await page.route("**/chat/events?*", hold_stream, times=1)
    await page.route("**/chat/messages", lose_first)
    frame = await open_chat(page)
    box = frame.get_by_role("textbox")
    turns = frame.locator(".me p")
    send = frame.get_by_label("Send", exact=True)
    try:
        async with page.expect_event(
            "requestfailed",
            predicate=lambda request: request.url.endswith("/chat/messages"),
        ):
            await ask(frame, "original")
            if arrival == "before":
                await expect(frame.locator(".them p")).to_have_count(1)
                release.set()
        await expect(send).to_be_enabled()
        if arrival != "before":
            await expect(box).to_have_value("original")
        if arrival == "reload":
            await page.reload()
            await open_chat(page)
        if arrival == "draft":
            await box.fill("new draft")
        if arrival == "edited":
            observer = await page.context.new_page()
            await observer.goto("/chat")
            await expect(observer.locator(".them p")).to_have_count(1)
            await box.fill("changed")
        if arrival in ("retry", "offline", "edited"):
            await expect(box).to_have_value(
                "changed" if arrival == "edited" else "original"
            )
            async with page.expect_response("**/chat/messages"):
                await box.press("Enter")
            assert (ids[0] == ids[1]) == (arrival != "edited")
    finally:
        release.set()
    expected = ["original", "changed"] if arrival == "edited" else ["original"]
    await expect(turns).to_have_text(expected)
    await expect(frame.locator(".them p")).to_have_count(len(expected))
    await expect(box).to_have_value("new draft" if arrival == "draft" else "")
    await expect(frame.get_by_role("alert")).to_be_hidden()


async def test_resume_tab_after_new_chat(page, wardline):
    """A second tab keeps its draft and can reopen the turn it actually sent."""
    await register(page, wardline)
    await page.goto("/")
    first = await open_chat(page)
    await ask(first, "first question")
    await expect(first.locator(".them p")).to_have_count(1)
    other = await page.context.new_page()
    await other.goto("/")
    second = await open_chat(other)
    box = second.get_by_role("textbox")
    await box.fill("another question")
    await first.get_by_text("New chat").click()
    await expect(first.locator(".me p")).to_have_count(0)
    await expect(box).to_have_value("another question")
    await box.press("Enter")
    await expect(second.get_by_text("another question", exact=True)).to_be_visible()
    await expect(second.locator(".them p")).to_have_count(2)
    context = page.context
    await other.close()
    await page.close()
    fresh = await context.new_page()
    await fresh.goto("/")
    resumed = await open_chat(fresh)
    await expect(resumed.locator(".me p")).to_have_text(
        ["first question", "another question"]
    )
    await expect(resumed.locator(".them p")).to_have_count(2)


async def test_sign_out_leaves_no_draft(page, wardline):
    """The next person using the tab cannot read a draft from browser storage."""
    await register(page, wardline)
    await page.goto("/")
    frame = await open_chat(page)
    await frame.get_by_role("textbox").fill("unsubmitted sample")
    await frame.get_by_label("Close live chat").click()
    await page.locator("summary").click()
    await page.get_by_text("Sign out").click()
    await expect(page).to_have_url(wardline + "/sign-in")
    assert await page.evaluate(
        "() => !JSON.stringify([localStorage, sessionStorage]).includes('unsubmitted sample')"
    )


async def test_late_reply_keeps_new_chat_active(page, wardline, replies):
    """A late support reply cannot override the person's choice of New chat."""
    await register(page, wardline)
    await page.goto("/")
    frame = await open_chat(page)
    replies.clear()
    await ask(frame, "first question")
    await expect(frame.get_by_text("Support is typing")).to_be_visible()
    await page.request.post("/chat/new", headers={"Origin": wardline})
    replies.set()
    await expect(frame.locator(".them p")).to_have_count(1)
    fresh = await page.context.new_page()
    await fresh.goto("/")
    resumed = await open_chat(fresh)
    await expect(resumed.locator(".said")).to_have_count(0)
