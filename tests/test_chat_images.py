"""Agent images over real HTTP, in Chrome and in the independent API check."""

import asyncio
import logging
import os
from base64 import b64encode
from pathlib import Path

import httpx2
import pytest
import test_agents_link
import test_chat_page
from conftest import serving
from fastapi import Response
from fastapi.responses import JSONResponse
from playwright.async_api import expect
from sqlalchemy import text
from test_agents_api import PNG, reply
from test_agents_link import FORM, TICKET
from test_chat_page import ACCOUNT, ask, open_chat, register
from test_chat_tickets import FILE, OFFLINE, THANKS, enter

from wardline.web import create_app

pytestmark = pytest.mark.anyio
replies = test_chat_page.replies
recorder = test_agents_link.recorder
PIXEL = b64encode(PNG).decode()
QUESTION = dict(TICKET, kind="question", text="Which step?", ticket=None)
LIMIT = 10 * 1024**2


@pytest.fixture
def custom(app, recorder):
    """Let the test server supply replies outside the practice scenarios."""
    agents, _, state = recorder
    app.state.chats.agents = agents
    return state


async def test_practice_images(practice):
    """Check identical ordered bytes on replay and keyword priority."""
    async with httpx2.AsyncClient(
        base_url=practice, headers={"Authorization": "Bearer practice"}
    ) as client:
        data = dict(FORM, text="Show me a PICTURE")
        first = reply(await client.post("/messages", data=data))
        assert len(first.get("images", [])) == 2
        assert first == reply(await client.post("/messages", data=data))
        data.update(message_id="d" * 32, text="picture unclear")
        result = reply(await client.post("/messages", data=data))
        assert result["kind"] == "question" and not result.get("images")


async def test_api_images(recorder):
    """Accept old and extended responses but catch a GIF in a mixed batch."""
    agents, _, state = recorder
    async with httpx2.AsyncClient(
        base_url=agents._url, headers={"Authorization": "Bearer practice"}
    ) as client:
        for fields in [{}, {"images": []}, {"images": [PIXEL]}]:
            state.response = JSONResponse(QUESTION | fields)
            assert (
                reply(await client.post("/messages", data=dict(FORM, text="help")))
                == QUESTION | fields
            )
        state.response = JSONResponse(dict(QUESTION, images=[PIXEL, "R0lGODlh"]))
        with pytest.raises(AssertionError):
            reply(await client.post("/messages", data=dict(FORM, text="help")))


async def practice_pair(frame):
    """Verify ordering and real image loading, including after navigation."""
    answer = frame.locator(".them").last
    await expect(answer).to_contain_text("Practice reply.")
    await expect(answer.locator("p + a + a + ul + .asks")).to_have_count(1)
    for i in (1, 2):
        label = f"Image {i} of 2 from support, opens in a new tab"
        link = answer.get_by_role("link", name=label)
        image = link.locator("img")
        await expect(image).to_have_js_property("naturalWidth", 800)
        src = await image.get_attribute("src")
        assert src.endswith(f"/images/{i}") and await link.get_attribute("href") == src
        response = await image.page.request.get(await image.evaluate("img => img.src"))
        assert (
            await response.body() == Path(f"src/wardline/practice-{i}.png").read_bytes()
        )


async def test_live_pair(page, replies, database, caplog):
    """Keep the two manual images across tabs, reload, reopening and rating."""
    frame = await enter(page)
    other = await page.context.new_page()
    await other.goto("/")
    second = await open_chat(other)
    caplog.set_level(logging.DEBUG)
    await frame.locator("input[type=file]").set_input_files(FILE)
    await ask(frame, "Show me a picture")
    for view in (frame, second):
        await practice_pair(view)
        await expect(view.get_by_text("Did this help?")).to_be_visible()
    await other.close()
    await page.reload()
    frame = await open_chat(page)
    await practice_pair(frame)
    await frame.locator(".shut").click()
    frame = await open_chat(page)
    await practice_pair(frame)
    async with page.expect_popup() as popup:
        await frame.locator(".them img").last.click()
    tab = await popup.value
    assert tab.url.endswith("/images/2")
    await expect(tab.locator("img")).to_have_js_property("naturalWidth", 800)
    await tab.close()
    await frame.get_by_text("Yes", exact=True).click()
    await expect(frame.get_by_text(THANKS)).to_be_visible()
    await practice_pair(frame)
    for file in database.parent.iterdir():
        assert b"private-pixels" not in file.read_bytes()
    for private in (
        ACCOUNT["name"],
        ACCOUNT["email"],
        "Show me a picture",
        os.environ["WARDBOOK_TOKEN"],
        "Bearer practice",
        "iVBORw0",
        "private-pixels",
    ):
        assert private not in caplog.text


async def test_repeated_picture_prompt(page, replies):
    """Keep both pairs distinct for repeated maximum-length Arabic prompts."""
    frame = await enter(page, "RIS")
    await ask(frame, "")
    await expect(frame.locator(".me")).to_have_count(0)
    prompt = "أرني صورة café ".ljust(9993, "é") + "PICTURE"
    for count in (1, 2):
        await ask(frame, prompt)
        await expect(frame.locator(".them")).to_have_count(count)
        answer = frame.locator(".them").last
        await expect(answer.locator("p")).to_contain_text("رد تجريبي")
        for i in range(2):
            await expect(answer.locator("img").nth(i)).to_have_js_property(
                "naturalWidth", 800
            )
    links = await frame.locator(".them a").evaluate_all("links => links.map(a => a.href)")
    assert len(set(links)) == 4


async def test_keyboard(page, replies):
    """Tab to both images, see focus and open each with Enter."""
    frame = await enter(page)
    await ask(frame, "picture")
    await expect(frame.get_by_role("link")).to_have_count(2)
    await frame.get_by_role("log").focus()
    for i in (1, 2):
        await page.keyboard.press("Tab")
        link = frame.get_by_role("link").nth(i - 1)
        await expect(link).to_be_focused()
        assert await link.evaluate(
            "a => parseFloat(getComputedStyle(a).outlineWidth) > 0"
        )
        async with page.expect_popup() as popup:
            await page.keyboard.press("Enter")
        tab = await popup.value
        assert tab.url.endswith(f"/images/{i}")
        await tab.close()


async def test_private(page, replies, wardline):
    """Deny foreign and missing images and redirect signed-out readers."""
    frame = await enter(page)
    await ask(frame, "picture")
    await expect(frame.locator(".them")).to_have_count(1)
    mid = (await frame.locator(".them").get_attribute("id"))[2:]
    mine = (await frame.locator(".me").get_attribute("id"))[2:]
    path = f"/chat/messages/{mid}/images/"
    response = await page.request.get(path + "1")
    assert response.status == 200
    assert response.headers["content-type"] == "image/png"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-store"
    for missing in (
        path + "0",
        path + "3",
        path + "x",
        path.replace(mid, mine) + "1",
        path.replace(mid, "0" * 32) + "1",
    ):
        assert (await page.request.get(missing)).status == 404
    await page.context.clear_cookies()
    assert (await page.request.get(path + "1")).url == wardline + "/sign-in"
    await register(page, wardline, email="second@example.org")
    assert (await page.request.get(path + "1")).status == 404


async def test_reply_kinds(page, custom):
    """Show images on all non-answer kinds, including escalation."""
    frame = await enter(page)
    for kind in ("question", "refusal", "ticket"):
        data = TICKET if kind == "ticket" else QUESTION
        custom.response = JSONResponse(dict(data, kind=kind, images=[PIXEL]))
        await ask(frame, kind)
        await expect(
            frame.locator(f'[data-kind="{kind}"] p + a img')
        ).to_have_js_property("naturalWidth", 1)
    await frame.get_by_text("Start a new chat").click()
    await expect(frame.get_by_role("textbox")).to_be_focused()
    custom.response = JSONResponse(
        dict(
            QUESTION,
            kind="answer",
            sources=[{"manual": "Manual", "section": "Steps", "page": 1}],
        )
    )
    await ask(frame, "help")
    await expect(frame.get_by_text("Did this help?")).to_be_visible()
    custom.response = Response(status_code=204)
    await frame.get_by_text("No", exact=True).click()
    await expect(frame.get_by_text("Open ticket", exact=True)).to_be_visible()
    custom.response = JSONResponse(dict(TICKET, images=[PIXEL]))
    await frame.get_by_text("Open ticket", exact=True).click()
    await expect(frame.locator("[data-kind=ticket] p + a img")).to_have_js_property(
        "naturalWidth", 1
    )


async def test_counts(page, custom):
    """Accept omitted, empty, one and ten, then reject eleven."""
    frame = await enter(page)
    for i, count in enumerate((None, 0, 1, 10, 11), 1):
        fields = {} if count is None else {"images": [PIXEL] * count}
        custom.response = JSONResponse(QUESTION | fields)
        await ask(frame, str(count))
        if count == 11:
            await expect(frame.get_by_text(OFFLINE)).to_be_visible()
        else:
            await expect(frame.locator(".them")).to_have_count(i)
            await expect(frame.locator(".them").last.locator("a")).to_have_count(
                count or 0
            )
            for number in range(1, (count or 0) + 1):
                label = f"Image {number} of {count} from support, opens in a new tab"
                image = frame.get_by_role("img", name=label)
                await expect(image).to_have_js_property("naturalWidth", 1)
                assert (await image.get_attribute("src")).endswith(f"/images/{number}")


async def test_invalid_batches(page, custom, app):
    """Reject the entire batch, then allow the same turn to be retried."""
    frame = await enter(page)
    for i, bad in enumerate(
        (
            "R0lGODlh",
            "PHN2Zz4=",
            "",
            PIXEL + "!",
            "data:image/png;base64," + PIXEL,
            b64encode(PNG.ljust(LIMIT + 1)).decode(),
        )
    ):
        custom.response = JSONResponse(dict(QUESTION, images=[PIXEL, bad]))
        await ask(frame, f"Batch {i}")
        await expect(frame.get_by_text(OFFLINE)).to_be_visible()
        await expect(frame.locator(".them")).to_have_count(i)
        custom.response = JSONResponse(dict(QUESTION, images=[PIXEL]))
        await frame.get_by_text("Send again").click()
        await expect(frame.locator(".them img")).to_have_count(i + 1)
        with app.state.sessions() as db:
            assert db.scalar(text("SELECT count(*) FROM image")) == i + 1


async def test_maximum(page, custom):
    """Apply the limit after decoding."""
    frame = await enter(page)
    custom.response = JSONResponse(
        dict(QUESTION, images=[b64encode(PNG.ljust(LIMIT)).decode()])
    )
    await ask(frame, "large")
    await expect(frame.locator(".them img")).to_have_js_property("naturalWidth", 1)


@pytest.mark.parametrize("product", ["PACS", "RIS"])
async def test_proportions(page, custom, product):
    """Use real JPEG, wide, tall and single-pixel files in both layouts."""
    frame = await enter(page, product)
    images = await page.evaluate("""() => [[400,300,'jpeg'],[3000,100,'png'],[100,3000,'png']].map(
      ([width,height,type]) => Object.assign(document.createElement('canvas'),{width,height})
        .toDataURL('image/'+type).split(',')[1])""")
    custom.response = JSONResponse(dict(QUESTION, images=images + [PIXEL]))
    await ask(frame, "sizes")
    pictures = frame.locator(".them img")
    await expect(pictures).to_have_count(4)
    response = await page.request.get(await pictures.first.get_attribute("src"))
    assert response.headers["content-type"] == "image/jpeg"
    for width in (390, 1280):
        await page.set_viewport_size({"width": width, "height": 800})
        assert await frame.get_by_role("log").evaluate(
            "el => el.scrollWidth <= el.clientWidth && document.documentElement.scrollWidth <= innerWidth"
        )
        for i, natural in enumerate([400, 3000, 100, 1]):
            image = pictures.nth(i)
            await expect(image).to_have_js_property("naturalWidth", natural)
            assert await image.evaluate("""img => {
              const {width,height} = img.getBoundingClientRect();
              const ratio = img.naturalWidth/img.naturalHeight;
              return width > 0 && width <= img.closest('.them').clientWidth && height <= 320 &&
                Math.abs(width/height/ratio - 1) < .01;
            }""")


async def test_upgrade_and_restart(browser, app, replies, database):
    """Reopen a populated pre-image schema, then restart with images."""
    context = await browser.new_context()
    page = await context.new_page()
    try:
        for step in range(3):
            if step == 1:
                with app.state.sessions.begin() as db:
                    db.execute(text("DROP TABLE IF EXISTS image"))
            current = create_app(
                database.parent, app.state.wardbook, app.state.chats.agents
            )
            with serving(
                current, timeout_graceful_shutdown=1, access_log=False, log_config=None
            ) as url:
                if not step:
                    await register(page, url)
                else:
                    await page.request.post(
                        url + "/sign-in", form=ACCOUNT, headers={"Origin": url}
                    )
                await page.goto(url)
                frame = await open_chat(page)
                if not step:
                    await ask(frame, "old message")
                    await expect(frame.locator(".them")).to_have_count(1)
                await expect(frame.get_by_text("old message")).to_be_visible()
                if step == 1:
                    await ask(frame, "picture")
                if step:
                    await expect(frame.locator(".them")).to_have_count(2)
                    await practice_pair(frame)
                await page.goto("about:blank")
    finally:
        await context.close()


async def test_slow_images(page, replies):
    """Follow loaded images only until the reader scrolls away."""
    frame = await enter(page)
    log = frame.get_by_role("log")
    for i, up in enumerate((False, True), 1):
        ready = asyncio.Event()

        async def hold(route, *, ready=ready):
            """Delay delivery until the reader has chosen a position."""
            await ready.wait()
            await route.continue_()

        await page.route("**/images/*", hold)
        await ask(frame, "picture\n" + "step\n" * 40)
        await expect(log.locator(".them")).to_have_count(i)
        await expect(log.locator(".them img")).to_have_count(2 * i)
        if up:
            await log.evaluate("el => el.scrollTop = 50")
            await expect(log).to_have_js_property("scrollTop", 50)
            await log.evaluate(
                "el => new Promise(resolve => requestAnimationFrame(resolve))"
            )
        ready.set()
        await practice_pair(frame)
        await page.unroute("**/images/*", hold)
        if up:
            await expect(log).to_have_js_property("scrollTop", 50)
        else:
            assert await log.evaluate(
                "el => el.scrollHeight - el.clientHeight - el.scrollTop <= 1"
            )
