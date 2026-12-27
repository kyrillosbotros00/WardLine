# WardLine

WardLine is a live chat demo for simulated PACS, RIS and ERP screens. It connects hospital staff with support agents.

Run the tests with `uv run pytest` and check style with `uv run ruff check`. Browser tests use the installed Chrome.

## Try the product screens

Set `WARDBOOK_URL` to a demo WardBook and `WARDBOOK_TOKEN` to its `live-chat` token. Set `AGENTS_TOKEN` to the shared secret and `WARDLINE_DATA` to a private data folder. The default folder is `data`. The default URLs are `http://localhost:8001` for WardBook and `http://localhost:8003` for `AGENTS_URL`.

Run `uv run wardline serve` and open [Sign up](http://localhost:8002/sign-up). Choose a customer, branch and product. If an installation disappears during sign-up, choose an available replacement before submitting again. Open **About** under your name to see the version. Choose **Live chat** in the same menu to ask a question.

For practice replies, run `uv run wardline practice` in another terminal with the same `AGENTS_TOKEN`. Press Enter to send or Shift+Enter for a new line. While waiting for a reply, you can type your next message and attach a screenshot. Closing the panel keeps your draft. After a reload, choose **Live chat** to reopen the last conversation you started or wrote in. **New chat** starts an empty conversation. If the connection drops, retry the unchanged message to avoid sending it twice.

Paste, drop or choose one PNG or JPEG up to 10 MB. Leave out patient names. WardLine forwards the screenshot without its original filename. The tab keeps it in memory for **Send again**. After a reload, attach it again before retrying. If another tab retries first, your draft and its picture stay in this tab.

Choose **Yes** or **No** under an answer. After **No**, choose **Open ticket** or **No, thanks**. A ticket ends the chat. Reopen **Live chat** to refresh its status from WardBook, or choose **Start a new chat**.

WardLine reads customer profiles, installed products and ticket status through WardBook’s MCP endpoint. The tests start their own WardBook with demo data on a free local port. The pinned WardBook package is only needed for development.

## Try the agents’ API

Set `AGENTS_TOKEN` to a shared secret and run `uv run wardline practice`. Open [the practice page](http://localhost:8003/docs), press **Authorize** and enter the secret. Try “unclear”, “problem”, “weather”, “limit” or “busy”. The program keeps replies in memory and uses one demo ticket.

Run `uv run pytest tests/test_agents_api.py` for the ten HTTP checks. By default they start both demo servers. To check your own agents, see [the API and connection settings](docs/agents-api.md#7-the-api-check). Use a demo WardBook because real agents can open tickets.
