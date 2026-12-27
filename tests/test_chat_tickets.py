"""Chrome checks for attachments, feedback and ticket follow-up."""

import asyncio
import logging
import os
from base64 import b64decode

import pytest
import test_chat_page as chat_page
from conftest import serving
from playwright.async_api import expect
from sqlalchemy import select
from test_chat_page import ACCOUNT, ask, open_chat, register
from wardbook.models import Case
from wardbook.records import update_case

from wardline.agents_link import Agents
from wardline.practice import create_app

pytestmark = pytest.mark.anyio
replies = chat_page.replies
THANKS = "Thanks. That's noted."
OFFLINE = "No reply. Support can't be reached right now."
INVALID = "Add a PNG or JPEG image."
LARGE = "The screenshot is larger than 10 MB."
PNG = b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)
FILE = {
    "name": "private.png",
    "mimeType": "image/png",
    "buffer": PNG + b"private-pixels",
}


@pytest.fixture
def uploads():
    """Keep the browser uploads for the duration of one test."""
    return []


@pytest.fixture
def wardline(app, replies, uploads):
    """Observe the actual multipart bytes at the HTTP boundary."""

    @app.middleware("http")
    async def inspect_upload(request, call_next):
        """Capture only message forms."""
        if request.url.path == "/chat/messages" or request.url.path.endswith("/again"):
            uploads.append(await request.body())
        return await call_next(request)

    with serving(
        app, timeout_graceful_shutdown=1, access_log=False, log_config=None
    ) as url:
        yield url


async def enter(page, product="PACS"):
    """Open a real account in the product frame."""
    await page.goto("/sign-in")
    await register(page, await page.evaluate("location.origin"), product=product)
    await page.goto("/")
    return await open_chat(page)


async def key(page, frame, name):
    """Reach an enabled button by keyboard and check its visible focus ring."""
    button = frame.get_by_role("button", name=name, exact=True).last
    await expect(button).to_be_enabled()
    for _ in range(30):
        await page.keyboard.press("Tab")
        if await button.evaluate("b => b.matches(':focus-visible')"):
            assert await button.evaluate(
                "b => parseFloat(getComputedStyle(b).outlineWidth) > 0"
            )
            await page.keyboard.press("Enter")
            return
    pytest.fail(f"Cannot tab to {name}")


async def check(frame):
    """Measure rendered foregrounds against the nearest opaque background."""
    failures = await frame.locator("main").evaluate(r"""
    root => {
      const channels = rgb => rgb.match(/\d+/g).slice(0,3).map(Number);
      function light(rgb) {
        const values = rgb.map(n => n/255)
          .map(c => c <= .04045 ? c/12.92 : ((c+.055)/1.055)**2.4);
        return .2126*values[0] + .7152*values[1] + .0722*values[2] + .05;
      }
      const bad = [];
      for (const el of root.querySelectorAll('*')) {
        if (!el.getClientRects().length || el.disabled) continue;
        if (!el.placeholder && ![...el.childNodes].some(n => n.nodeType===3 && n.data.trim())) continue;
        let parent = el;
        while (getComputedStyle(parent).backgroundColor === 'rgba(0, 0, 0, 0)') parent = parent.parentElement;
        const bg = channels(getComputedStyle(parent).backgroundColor);
        for (const pseudo of el.placeholder ? [null, '::placeholder'] : [null]) {
          const style = getComputedStyle(el, pseudo);
          const ink = channels(style.color).map((c,i) => c*style.opacity + bg[i]*(1-style.opacity));
          const ratio = light(ink)/light(bg);
          if (Math.max(ratio,1/ratio)<4.5) bad.push(el.outerHTML);
        }
      }
      return bad;
    }""")
    assert not failures
    for version in ("5.0.3.1123", "5.1.0.96"):
        await expect(frame.locator("main")).not_to_contain_text(version)


async def choose(page, frame):
    """Use the actual file chooser."""
    async with page.expect_file_chooser() as dialog:
        await key(page, frame, "Add a screenshot")
    await (await dialog.value).set_files(FILE)
    await expect(frame.get_by_alt_text("Your screenshot")).to_be_visible()


@pytest.mark.parametrize("product", ["PACS", "RIS"])
async def test_picture(page, database, caplog, product, uploads):
    """Replace images, reject invalid choices and send with or without text."""
    frame = await enter(page, product)
    box = frame.get_by_role("textbox")
    await box.fill("Écran مرحبا")
    picture = frame.get_by_alt_text("Your screenshot")
    for event, width in [("paste", 20), ("drop", 40)]:
        await box.evaluate(
            """async (box, [type, width]) => {
          const canvas = document.createElement('canvas');
          canvas.width = width;
          const file = await new Promise(resolve => canvas.toBlob(resolve));
          const data = new DataTransfer();
          data.items.add(new File([file], 'private.png', {type:'image/png'}));
          box.dispatchEvent(type === 'paste'
            ? new ClipboardEvent(type, {clipboardData:data,bubbles:true})
            : new DragEvent(type, {dataTransfer:data,bubbles:true}));
        }""",
            [event, width],
        )
        await expect(picture).to_have_js_property("naturalWidth", width)
    await choose(page, frame)
    await expect(picture).to_have_js_property("naturalWidth", 1)
    await frame.locator("input[type=file]").set_input_files(
        FILE | {"buffer": b"GIF89a"}
    )
    await expect(frame.get_by_role("alert")).to_have_text(INVALID)
    await expect(picture).to_be_visible()
    await check(frame)
    await key(page, frame, "Remove")
    await expect(picture).to_be_hidden()
    for file, reason in [
        (FILE | {"mimeType": "image/gif", "buffer": b"GIF89a"}, INVALID),
        (FILE | {"buffer": b"GIF89a"}, INVALID),
        (FILE | {"buffer": PNG.ljust(12 * 1024**2, b"x")}, LARGE),
    ]:
        await frame.locator("input[type=file]").set_input_files(file)
        await expect(frame.get_by_role("alert")).to_have_text(reason)
        await expect(box).to_have_value("Écran مرحبا")
        await expect(picture).to_be_hidden()
        await check(frame)
    await expect(frame.locator(".me")).to_have_count(0)
    caplog.set_level(logging.DEBUG)
    for count in (1, 2):
        await choose(page, frame)
        assert await page.evaluate("!localStorage.length && !sessionStorage.length")
        async with page.expect_response("**/chat/messages"):
            await key(page, frame, "Send")
        body = uploads.pop()
        assert b"private.png" not in body and FILE["buffer"] in body
        await expect(frame.get_by_text("Did this help?")).to_have_count(count)
        await expect(frame.get_by_text("Screenshot sent, not saved")).to_have_count(
            count
        )
        await expect(picture).to_be_hidden()
        await check(frame)
    await expect(frame.locator(".me p")).to_have_text(["Écran مرحبا", "Screenshot"])
    for path in database.parent.iterdir():
        assert b"private-pixels" not in path.read_bytes()
    for private in (
        "private.png",
        "private-pixels",
        "Écran",
        ACCOUNT["name"],
        ACCOUNT["email"],
        os.environ["WARDBOOK_TOKEN"],
        "Bearer practice",
    ):
        assert private not in caplog.text


@pytest.mark.parametrize("product", ["PACS", "RIS"])
async def test_retries(page, product, replies):
    """Retry in place without taking the next draft or sending during a turn."""
    frame = await enter(page, product)
    for count, (question, reason) in enumerate(
        [
            (
                "What is the limit?",
                "Not sent. Your hospital has sent many messages. Try again in 60 seconds.",
            ),
            (
                "Is the archive busy?",
                "Not sent. Support is busy. Try again in 5 seconds.",
            ),
        ],
        1,
    ):
        if count == 1:
            await choose(page, frame)
        await ask(frame, question)
        await expect(frame.get_by_text(reason)).to_be_visible()
        await check(frame)
        if count == 2:
            await choose(page, frame)
        await key(page, frame, "Send again")
        await expect(frame.locator(".them")).to_have_count(count)
        await expect(frame.locator(".me")).to_have_count(count)
    await expect(frame.get_by_alt_text("Your screenshot")).to_be_visible()
    await key(page, frame, "No")
    await expect(frame.get_by_text("Open ticket")).to_be_visible()
    await ask(frame, "busy")
    await expect(frame.get_by_text("Send again")).to_be_visible()
    replies.clear()
    await ask(frame, "waiting")
    await expect(frame.get_by_text("Support is typing")).to_be_visible()
    for name in ("Open ticket", "Send again"):
        await expect(frame.get_by_text(name)).to_be_disabled()
    await check(frame)
    replies.set()
    await expect(frame.get_by_text("Open ticket")).to_be_enabled()
    await page.reload()
    frame = await open_chat(page)
    await key(page, frame, "Send again")
    await expect(frame.get_by_role("alert")).to_have_text(
        "Add the screenshot again, then press Send again."
    )
    await check(frame)
    await choose(page, frame)
    await frame.get_by_role("textbox").fill("next")
    await key(page, frame, "Send again")
    await expect(frame.locator(".them")).to_have_count(4)
    await expect(frame.get_by_role("textbox")).to_have_value("next")
    await expect(frame.get_by_alt_text("Your screenshot")).to_be_hidden()


@pytest.mark.parametrize("product", ["PACS", "RIS"])
async def test_feedback(page, product):
    """Both tabs and a reload agree on Yes and declining a ticket."""
    frame = await enter(page, product)
    other = await page.context.new_page()
    await other.goto("/chat")
    await ask(frame, "first")
    await key(page, frame, "Yes")
    for tab in (frame, other):
        await expect(tab.get_by_text(THANKS)).to_be_visible()
    await other.reload()
    await expect(other.get_by_text(THANKS)).to_be_visible()
    await check(frame)
    await ask(frame, "second")
    await key(page, frame, "No")
    await key(page, frame, "No, thanks")
    for tab in (frame, other):
        await expect(tab.get_by_text(THANKS)).to_have_count(2)
        await expect(tab.get_by_text("00001001")).to_have_count(0)
    await check(frame)


@pytest.mark.parametrize("product", ["PACS", "RIS"])
async def test_ticket(page, product, wardbook, stop_book, caplog):
    """Refresh the ticket from MCP on reopen and retire every old action."""
    frame = await enter(page, product)
    caplog.set_level(logging.DEBUG)
    await ask(frame, "private question")
    await key(page, frame, "No")
    await expect(frame.get_by_text("Open a ticket for an engineer?")).to_be_visible()
    await check(frame)
    await key(page, frame, "Open ticket")
    current = frame.locator('[aria-current="step"]')
    number = frame.get_by_text("00001001")
    await expect(current).to_have_text("Open")
    await expect(frame.locator(".track li")).to_have_text(
        ["Open", "In progress", "Closed"]
    )
    assert await current.evaluate("""el => {
        const active = getComputedStyle(el);
        const later = getComputedStyle(el.nextElementSibling);
        return +active.fontWeight > +later.fontWeight && +active.opacity > +later.opacity;
    }""")
    await expect(number).to_be_visible()
    await expect(frame.get_by_text(THANKS)).to_be_visible()
    await expect(
        frame.get_by_text("Open a ticket for an engineer.", exact=True)
    ).to_have_count(1)
    await check(frame)
    for status in ("In progress", "Closed", None):
        if status:
            with wardbook.begin() as db:
                case = db.scalar(select(Case).where(Case.CaseNumber == "00001001"))
                update_case(
                    db, case, status, case.Type, "Fixed" if status == "Closed" else None
                )
        else:
            stop_book.close()
        await key(page, frame, "Close live chat")
        await expect(page.locator("iframe")).to_be_hidden()
        await page.keyboard.press("Enter")
        await page.keyboard.press("Tab")
        await page.keyboard.press("Enter")
        if status:
            await expect(current).to_have_text(status)
        else:
            await expect(frame.get_by_text("Closed")).to_have_count(0)
        await expect(number).to_be_visible()
        await expect(frame.get_by_text("Start a new chat")).to_be_focused()
        await check(frame)
    await key(page, frame, "Start a new chat")
    await expect(frame.get_by_role("textbox")).to_be_focused()
    await expect(frame.locator(".said")).to_have_count(0)
    await check(frame)
    await ask(frame, "busy")
    await expect(frame.get_by_text("Send again")).to_be_visible()
    await ask(frame, "question")
    await expect(frame.get_by_text("Did this help?")).to_be_visible()
    await ask(frame, "We have a problem")
    await expect(current).to_have_text("Open")
    await expect(number).to_be_visible()
    await expect(frame.get_by_role("textbox")).to_have_count(0)
    await expect(frame.get_by_text("Did this help?")).to_have_count(0)
    await expect(frame.locator(".said button")).to_have_count(0)
    await expect(frame.get_by_text("busy", exact=True)).to_be_visible()
    await check(frame)
    for private in (
        "private question",
        ACCOUNT["name"],
        ACCOUNT["email"],
        os.environ["WARDBOOK_TOKEN"],
        "Bearer practice",
    ):
        assert private not in caplog.text


@pytest.mark.parametrize("product", ["PACS", "RIS"])
async def test_outage(page, product, app):
    """Keep choices available on failed ratings and retry a ticket only once."""
    frame = await enter(page, product)
    with serving(create_app("practice", 0)) as url:
        app.state.chats.agents = Agents(url, "practice")
    await ask(frame, "help")
    await expect(frame.get_by_text(OFFLINE)).to_be_visible()
    await check(frame)
    with serving(create_app("practice", 0)) as url:
        app.state.chats.agents = Agents(url, "practice")
        await key(page, frame, "Send again")
        await expect(frame.get_by_text("Did this help?")).to_be_visible()
    await key(page, frame, "Yes")
    await expect(frame.get_by_role("alert")).to_have_text(
        "Not saved. Try again in a moment."
    )
    await check(frame)
    with serving(create_app("practice", 0)) as url:
        app.state.chats.agents = Agents(url, "practice")
        await key(page, frame, "No")
        await expect(frame.get_by_text("Open ticket")).to_be_visible()
    await key(page, frame, "Open ticket")
    await expect(frame.get_by_text(OFFLINE)).to_be_visible()
    await expect(frame.get_by_text(THANKS)).to_be_visible()
    await check(frame)
    with serving(create_app("practice", 0)) as url:
        app.state.chats.agents = Agents(url, "practice")
        await key(page, frame, "Send again")
        await expect(frame.get_by_text("00001001")).to_be_visible()
        await expect(
            frame.get_by_text("Open a ticket for an engineer.", exact=True)
        ).to_have_count(1)


async def test_resume_retry(page, wardline):
    """A retry in a second tab can be reopened after New chat elsewhere."""
    frame = await enter(page)
    await ask(frame, "busy")
    await expect(frame.get_by_text("Not sent. Support is busy.")).to_be_visible()
    await page.request.post("/chat/new", headers={"Origin": wardline})
    mid = (await frame.locator(".me").get_attribute("id"))[2:]
    response = await page.request.post(
        f"/chat/messages/{mid}/again", headers={"Origin": wardline}
    )
    assert response.status == 204
    await expect(frame.locator(".them")).to_have_count(1)
    await page.reload()
    frame = await open_chat(page)
    await expect(frame.locator(".me p")).to_have_text("busy")


async def lose_response(frame):
    """Discard the next response after Chrome has sent the actual bytes."""
    await frame.locator("main").evaluate("""() => {
          const send = window.fetch;
          window.fetch = async (...args) => {
            window.fetch = send;
            await send(...args);
            throw new TypeError("Lost response");
          };
        }""")


async def test_lost_picture_response(page):
    """Repeat an unconfirmed upload without duplicating the turn."""
    release = asyncio.Event()

    async def delay(route):
        """Delay live confirmation independently of the POST."""
        await release.wait()
        await route.continue_()

    await page.route("**/chat/events?*", delay, times=1)
    try:
        frame = await enter(page)
        await choose(page, frame)
        await lose_response(frame)
        await ask(frame, "photo")
        await expect(frame.get_by_role("alert")).to_be_visible()
        await expect(frame.get_by_alt_text("Your screenshot")).to_be_visible()
        async with page.expect_response("**/chat/messages"):
            await key(page, frame, "Send")
    finally:
        release.set()
    await expect(frame.locator(".them")).to_have_count(1)
    await expect(frame.locator(".me p")).to_have_text(["photo"])
    await expect(frame.get_by_alt_text("Your screenshot")).to_be_hidden()


async def test_stale_choices(page, wardline):
    """A stale decline or conflicting rating cannot overwrite the first choice."""
    frame = await enter(page)
    await ask(frame, "first")
    await expect(frame.locator(".them")).to_have_count(1)
    mid = (await frame.locator(".them").get_attribute("id"))[2:]
    path = f"/chat/messages/{mid}/rating"
    for rating, status in [
        ("no", 204),
        ("yes", 204),
        ("declined", 204),
        ("declined", 404),
    ]:
        response = await page.request.post(
            path, headers={"Origin": wardline}, form={"rating": rating}
        )
        assert response.status == status
    await expect(frame.get_by_text(THANKS)).to_be_visible()
    await page.reload()
    frame = await open_chat(page)
    await expect(frame.get_by_text(THANKS)).to_be_visible()


@pytest.mark.parametrize("action", ["Yes", "Send again", "Open ticket"])
async def test_delayed_confirmation(page, action):
    """A live confirmation clears a lost POST warning and consumes a retry image."""
    frame = await enter(page)
    if action == "Send again":
        await choose(page, frame)
        await ask(frame, "busy")
        await expect(frame.get_by_text(action)).to_be_visible()
    else:
        await ask(frame, "help")
        await expect(frame.get_by_text("Did this help?")).to_be_visible()
        if action == "Open ticket":
            await key(page, frame, "No")
            await expect(frame.get_by_text(action)).to_be_visible()
    await page.reload()
    release = asyncio.Event()

    async def delay(route):
        """Deliver the live update only after the warning."""
        await release.wait()
        await route.continue_()

    await page.route("**/chat/events?*", delay, times=1)
    try:
        frame = await open_chat(page)
        if action == "Send again":
            await choose(page, frame)
        await lose_response(frame)
        await key(page, frame, action)
        await expect(frame.get_by_role("alert")).to_be_visible()
    finally:
        release.set()
    result = {"Yes": THANKS, "Send again": "Did this help?", "Open ticket": "00001001"}
    await expect(frame.get_by_text(result[action])).to_be_visible()
    await expect(frame.get_by_role("alert")).to_be_hidden()
    await expect(frame.get_by_alt_text("Your screenshot")).to_be_hidden()


async def test_jpeg_at_limit(page, uploads):
    """Send the largest allowed JPEG and repeat the same multilingual message."""
    frame = await enter(page)
    data = await page.evaluate(
        "() => document.createElement('canvas').toDataURL('image/jpeg').split(',')[1]"
    )
    jpeg = b64decode(data).ljust(10 * 1024**2, b"\0")
    file = {"name": "écran-صورة.jpg", "mimeType": "image/jpeg", "buffer": jpeg}
    picker = frame.locator("input[type=file]")
    await picker.set_input_files(file | {"buffer": jpeg + b"x"})
    await expect(frame.get_by_role("alert")).to_have_text(LARGE)
    assert not uploads
    await picker.set_input_files(file)
    await expect(frame.get_by_alt_text("Your screenshot")).to_have_js_property(
        "naturalWidth", 300
    )
    text = "éمرحبا" * 1666 + "صورة"
    for count in (1, 2):
        await ask(frame, text)
        await expect(frame.get_by_text("رد تجريبي")).to_have_count(count)
        await expect(frame.locator(".shot")).to_have_count(1)
    first, second = uploads
    assert b'filename="screenshot.jpg"' in first and jpeg in first
    assert file["name"].encode() not in first
    assert b"filename=" not in second
    await expect(frame.locator(".me p")).to_have_text([text, text])


async def test_retry_keeps_images_separate(page, uploads):
    """Retry the failed picture while a different picture is ready to send."""
    frame = await enter(page)
    await choose(page, frame)
    await ask(frame, "busy")
    await expect(frame.get_by_text("Send again")).to_be_visible()
    draft = FILE | {"buffer": PNG + b"draft-pixels"}
    await frame.locator("input[type=file]").set_input_files(draft)
    await expect(frame.get_by_alt_text("Your screenshot")).to_be_visible()
    await frame.get_by_role("textbox").fill("résumé")
    async with page.expect_response("**/again"):
        await key(page, frame, "Send again")
    body = uploads[-1]
    assert FILE["buffer"] in body and draft["buffer"] not in body
    await expect(frame.locator(".them")).to_have_count(1)
    await expect(frame.get_by_alt_text("Your screenshot")).to_be_visible()
    await expect(frame.get_by_role("textbox")).to_have_value("résumé")
    async with page.expect_response("**/chat/messages"):
        await key(page, frame, "Send")
    body = uploads[-1]
    assert draft["buffer"] in body and FILE["buffer"] not in body
    await expect(frame.locator(".them")).to_have_count(2)


async def pause_updates(page):
    """Hold this tab's next live connection until explicitly released."""
    release = asyncio.Event()

    async def delay(route):
        """Keep the HTTP responses independent of live delivery."""
        await release.wait()
        await route.continue_()

    await page.route("**/chat/events?*", delay, times=1)
    return release


async def observe_post(tab, hold=False):
    """Signal after the browser handles a real POST, optionally delaying its return."""
    await tab.locator("main").evaluate(
        """(_, hold) => {
        const send = window.fetch;
        const gate = new Promise(resolve => window.releasePost = resolve);
        window.fetch = async (...args) => {
            window.fetch = send;
            const response = await send(...args);
            const status = response.status;
            if (hold) await gate;
            setTimeout(() => document.body.dataset.post = status, 0);
            return response;
        };
    }""",
        hold,
    )


@pytest.mark.parametrize("action", ["Send again", "Open ticket"])
async def test_accepted_before_live(page, replies, action):
    """A 204 must not unlock a second turn before live delivery."""
    frame = await enter(page)
    await ask(frame, "help")
    await frame.get_by_text("No", exact=True).click()
    await expect(frame.get_by_text("Open ticket")).to_be_visible()
    await ask(frame, "busy")
    await expect(frame.get_by_text("Send again")).to_be_visible()
    await page.reload()
    release = await pause_updates(page)
    replies.clear()
    try:
        frame = await open_chat(page)
        await observe_post(frame)
        await frame.get_by_text(action, exact=True).click()
        await expect(frame.locator("body")).to_have_attribute("data-post", "204")
        for name in ("Send", "Send again", "Open ticket"):
            assert await frame.get_by_role(
                "button", name=name, exact=True
            ).is_disabled()
        await ask(frame, "draft")
        await expect(frame.get_by_role("textbox")).to_have_value("draft")
        release.set()
        await expect(frame.get_by_text("Support is typing")).to_be_visible()
        await expect(frame.get_by_label("Send", exact=True)).to_be_disabled()
    finally:
        release.set()
        replies.set()
    if action == "Send again":
        await expect(frame.get_by_label("Send", exact=True)).to_be_enabled()
    else:
        await expect(frame.get_by_text("00001001")).to_be_visible()


@pytest.mark.parametrize("order", ["rejected", "live", "lost"])
async def test_other_retry_preserves_picture(page, replies, order):
    """Only the winner's picture is consumed, even if the losing POST is lost."""
    winner = await enter(page)
    await choose(page, winner)
    await ask(winner, "busy")
    await expect(winner.get_by_text("Send again")).to_be_visible()
    other = await page.context.new_page()
    release = await pause_updates(other)
    try:
        await other.goto("/chat")
        draft = FILE | {"buffer": PNG + b"other picture"}
        await other.locator("input[type=file]").set_input_files(draft)
        image = other.get_by_alt_text("Your screenshot")
        await expect(image).to_be_visible()
        await other.get_by_role("textbox").fill("other draft")
        replies.clear()
        await winner.get_by_text("Send again").click()
        await expect(winner.get_by_text("Support is typing")).to_be_visible()
        if order == "lost":
            await lose_response(other)
        else:
            await observe_post(other, hold=order == "live")
        async with other.expect_response("**/again") as response:
            await other.get_by_text("Send again").click()
        assert (await response.value).status == 400
        if order != "live":
            await expect(other.get_by_role("alert")).to_be_visible()
        release.set()
        await expect(other.get_by_text("Support is typing")).to_be_visible()
        if order == "live":
            await other.evaluate("releasePost()")
            await expect(other.locator("body")).to_have_attribute("data-post", "400")
        assert await image.is_visible()
        await expect(other.get_by_role("textbox")).to_have_value("other draft")
    finally:
        release.set()
        replies.set()


@pytest.mark.parametrize("action", ["Send", "Send again"])
async def test_live_reply_before_post(page, action):
    """A finished turn permits the next draft even when its HTTP response stalls."""
    frame = await enter(page)
    if action == "Send again":
        await ask(frame, "busy")
        await expect(frame.get_by_text(action)).to_be_visible()
    else:
        await frame.get_by_role("textbox").fill("first")
    await observe_post(frame, hold=True)
    try:
        await frame.get_by_role("button", name=action, exact=True).click()
        await expect(frame.get_by_text("Did this help?")).to_be_visible()
        assert await frame.get_by_label("Send", exact=True).is_enabled()
        await frame.get_by_role("textbox").fill("next")
    finally:
        await frame.locator("main").evaluate("() => releasePost()")
    await expect(frame.locator("body")).to_have_attribute("data-post", "204")
    await expect(frame.get_by_role("textbox")).to_have_value("next")


async def test_retry_twice_before_live(page):
    """A second refusal must not erase an earlier, unconfirmed successful upload."""
    frame = await enter(page)
    await choose(page, frame)
    await ask(frame, "busy")
    await expect(frame.get_by_text("Send again")).to_be_visible()
    await page.reload()
    release = await pause_updates(page)
    try:
        frame = await open_chat(page)
        await choose(page, frame)
        await lose_response(frame)
        await frame.get_by_text("Send again").click()
        await expect(frame.get_by_role("alert")).to_be_visible()
        observer = await page.context.new_page()
        await observer.goto("/chat")
        await expect(observer.get_by_text("Did this help?")).to_be_visible()
        async with page.expect_response("**/again") as response:
            await frame.get_by_text("Send again").click()
        assert (await response.value).status == 404
        await expect(frame.get_by_text("Send again")).to_be_enabled()
    finally:
        release.set()
    await expect(frame.get_by_text("Did this help?")).to_be_visible()
    await expect(frame.get_by_alt_text("Your screenshot")).to_be_hidden()
    await expect(frame.locator(".me")).to_have_count(1)


async def test_stale_retry_after_second_failure(page, app):
    """A delayed tab cannot unknowingly retry a newer failure with its own image."""
    frame = await enter(page)
    await choose(page, frame)
    await ask(frame, "busy")
    await expect(frame.get_by_text("Send again")).to_be_visible()
    other = await page.context.new_page()
    release = await pause_updates(other)
    try:
        await other.goto("/chat")
        await other.locator("input[type=file]").set_input_files(
            FILE | {"buffer": PNG + b"draft"}
        )
        await expect(other.get_by_alt_text("Your screenshot")).to_be_visible()
        with serving(create_app("practice", 0)) as url:
            app.state.chats.agents = Agents(url, "practice")
        await frame.get_by_text("Send again").click()
        await expect(frame.get_by_text(OFFLINE)).to_be_visible()
        async with other.expect_response("**/again") as response:
            await other.get_by_text("Send again").click()
        assert (await response.value).status == 404
    finally:
        release.set()
    await expect(other.get_by_text(OFFLINE)).to_be_visible()
    await expect(other.get_by_alt_text("Your screenshot")).to_be_visible()
    await expect(other.get_by_text("Send again")).to_be_enabled()


async def hold_request(frame):
    """Pause the next fetch before either confirmation can arrive."""
    await frame.locator("main").evaluate("""() => {
        const send = window.fetch;
        const gate = new Promise(resolve => window.sendNow = resolve);
        window.fetch = async (...args) => {
            window.fetch = send;
            await gate;
            return send(...args);
        };
    }""")


async def hold_picture(frame, file):
    """Select a real file and pause its header read."""
    await frame.locator("main").evaluate("""() => {
        const read = Blob.prototype.arrayBuffer;
        const gate = new Promise(resolve => window.readNow = resolve);
        Blob.prototype.arrayBuffer = async function() {
            Blob.prototype.arrayBuffer = read;
            document.body.dataset.reading = 'yes';
            await gate;
            return read.call(this);
        };
    }""")
    await frame.locator("input[type=file]").set_input_files(file)
    await expect(frame.locator("body")).to_have_attribute("data-reading", "yes")


@pytest.mark.parametrize("action", ["Send", "Send again"])
async def test_confirmation_during_picture_read(page, uploads, action):
    """Confirm A while the next attachment B is being validated."""
    frame = await enter(page)
    if action == "Send again":
        await choose(page, frame)
        await ask(frame, "busy")
        await expect(frame.get_by_text(action)).to_be_visible()
        await page.reload()
        frame = await open_chat(page)
    await choose(page, frame)
    await hold_request(frame)
    await frame.get_by_role("button", name=action, exact=True).click()
    box = frame.get_by_role("textbox")
    await box.fill("next draft")
    second = FILE | {"buffer": PNG + b"second image"}
    await hold_picture(frame, second)
    await frame.locator("main").evaluate("() => sendNow()")
    await expect(frame.get_by_text("Did this help?")).to_be_visible()
    send = frame.get_by_label("Send", exact=True)
    blocked = await send.is_disabled()
    await frame.locator("main").evaluate("() => readNow()")
    await expect(send).to_be_enabled()
    await expect(box).to_have_value("next draft")
    await send.click()
    await expect(frame.get_by_text("Did this help?")).to_have_count(2)
    assert second["buffer"] in uploads[-1] and FILE["buffer"] not in uploads[-1]
    assert blocked


async def test_retyped_draft_before_confirmation(page):
    """Identical text typed again after Submit belongs to the next draft."""
    frame = await enter(page)
    await hold_request(frame)
    await ask(frame, "same")
    box = frame.get_by_role("textbox")
    await box.fill("")
    await box.fill("same")
    await frame.locator("main").evaluate("() => sendNow()")
    await expect(frame.get_by_text("Did this help?")).to_be_visible()
    assert await box.input_value() == "same"


async def test_new_chat_transition(page):
    """The outgoing chat cannot accept another draft while navigation is pending."""
    frame = await enter(page)
    await hold_request(frame)
    await frame.get_by_text("New chat").click()
    box = frame.get_by_role("textbox")
    await box.press("a")
    typed = await box.input_value()
    can_attach = await frame.get_by_label("Add a screenshot").is_enabled()
    async with page.expect_response("**/chat"):
        await frame.locator("main").evaluate("() => sendNow()")
    await expect(box).to_be_focused()
    await expect(box).to_have_value("")
    assert not typed and not can_attach


async def test_attachment_error_before_confirmation(page):
    """An older successful send cannot hide a newer attachment refusal."""
    frame = await enter(page)
    await hold_request(frame)
    await ask(frame, "first")
    await frame.locator("input[type=file]").set_input_files(
        FILE | {"buffer": b"GIF89a"}
    )
    await expect(frame.get_by_role("alert")).to_have_text(INVALID)
    await frame.locator("main").evaluate("() => sendNow()")
    await expect(frame.get_by_text("Did this help?")).to_be_visible()
    assert await frame.get_by_role("alert").is_visible()


async def test_read_failure_keeps_draft(page):
    """An unreadable replacement must not leave the draft permanently disabled."""
    frame = await enter(page)
    await choose(page, frame)
    await frame.get_by_role("textbox").fill("keep this")
    await frame.locator("main").evaluate("""() => {
        const read = Blob.prototype.arrayBuffer;
        Blob.prototype.arrayBuffer = async function() {
            Blob.prototype.arrayBuffer = read;
            throw new DOMException('Read failed', 'NotReadableError');
        };
    }""")
    await frame.locator("input[type=file]").set_input_files(FILE)
    await expect(frame.get_by_label("Send", exact=True)).to_be_enabled()
    await expect(frame.get_by_role("alert")).to_be_visible()
    await expect(frame.get_by_alt_text("Your screenshot")).to_be_visible()
    await expect(frame.get_by_role("textbox")).to_have_value("keep this")


async def test_new_chat_failure_keeps_draft(page):
    """Stay editable with the same text and image if New chat fails."""
    frame = await enter(page)
    await choose(page, frame)
    box = frame.get_by_role("textbox")
    await box.fill("still here")
    await page.route("**/chat/new", lambda route: route.abort(), times=1)
    await frame.get_by_text("New chat").click()
    await expect(frame.get_by_role("alert")).to_be_visible()
    await expect(box).to_be_editable()
    await expect(box).to_have_value("still here")
    await expect(frame.get_by_alt_text("Your screenshot")).to_be_visible()
    await expect(frame.get_by_label("Send", exact=True)).to_be_enabled()


async def test_draft_while_reading_refusal(page, uploads):
    """Edits during a 400 response body read survive and can be sent."""
    frame = await enter(page)
    await frame.locator("main").evaluate("""() => {
        const read = Response.prototype.text;
        const gate = new Promise(resolve => window.readReason = resolve);
        Response.prototype.text = async function() {
            Response.prototype.text = read;
            document.body.dataset.refused = this.status;
            await gate;
            return read.call(this);
        };
    }""")
    await ask(frame, "   ")
    await expect(frame.locator("body")).to_have_attribute("data-refused", "400")
    box = frame.get_by_role("textbox")
    await box.fill("updated")
    await choose(page, frame)
    await frame.locator("main").evaluate("() => readReason()")
    await expect(frame.get_by_role("alert")).to_be_visible()
    await expect(box).to_have_value("updated")
    await box.press("Enter")
    await expect(frame.get_by_text("Did this help?")).to_be_visible()
    assert FILE["buffer"] in uploads[-1]
    await expect(frame.locator(".me p")).to_have_text("updated")


async def test_draft_during_feedback(page, app):
    """Neither a rating nor a failed ticket request consumes a new draft."""
    frame = await enter(page)
    await ask(frame, "question")
    await expect(frame.get_by_text("Did this help?")).to_be_visible()
    await hold_request(frame)
    await frame.get_by_text("No", exact=True).click()
    box = frame.get_by_role("textbox")
    await box.fill("next")
    await choose(page, frame)
    await frame.locator("main").evaluate("() => sendNow()")
    await expect(frame.get_by_text("Open ticket")).to_be_visible()
    await expect(box).to_have_value("next")
    await expect(frame.get_by_alt_text("Your screenshot")).to_be_visible()
    with serving(create_app("practice", 0)) as url:
        app.state.chats.agents = Agents(url, "practice")
    await hold_request(frame)
    await frame.get_by_text("Open ticket").click()
    await box.fill("next edit")
    await frame.locator("main").evaluate("() => sendNow()")
    await expect(frame.get_by_text(OFFLINE)).to_be_visible()
    await expect(box).to_have_value("next edit")
    await expect(frame.get_by_alt_text("Your screenshot")).to_be_visible()
