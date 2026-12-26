# WardLine

WardLine is a live chat demo for simulated PACS, RIS and ERP screens. It connects hospital staff with support agents.

Run the tests with `uv run pytest` and check style with `uv run ruff check`.

WardLine reads customer profiles, installed products and ticket status through WardBook’s MCP endpoint. The tests start their own WardBook with demo data on a free local port. The pinned WardBook package is only needed for development.
