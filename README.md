# WardLine

WardLine is a live chat demo for simulated PACS, RIS and ERP screens. It connects hospital staff with support agents.

Run the tests with `uv run pytest` and check style with `uv run ruff check`.

The chat engine saves messages and replies in SQLite. It forwards screenshots without saving them. If a call is interrupted or a reply cannot be saved, the person can retry with the same message ID. Run `uv run pytest tests/test_chat.py` to exercise the engine without pages.

WardLine reads customer profiles, installed products and ticket status through WardBook’s MCP endpoint. The tests start their own WardBook with demo data on a free local port. The pinned WardBook package is only needed for development.

## Try the agents’ API

Set `AGENTS_TOKEN` to a shared secret and run `uv run wardline practice`. Open [the practice page](http://localhost:8003/docs), press **Authorize** and enter the secret. Try “unclear”, “problem”, “weather”, “limit” or “busy”. The program keeps replies in memory and uses one demo ticket.

Run `uv run pytest tests/test_agents_api.py` for the ten HTTP checks. By default they start both demo servers. To check your own agents, see [the API and connection settings](docs/agents-api.md#7-the-api-check). Use a demo WardBook because real agents can open tickets.
