"""Start WardLine programs from the command line."""

import argparse
import os
from pathlib import Path

import uvicorn

from wardline import practice, web
from wardline.agents_link import Agents
from wardline.wardbook_link import WardBook


def main() -> None:
    """Run a single server on loopback unless a host is specified."""
    parser = argparse.ArgumentParser(prog="wardline")
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("practice", "serve"):
        commands.add_parser(command).add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()
    token = os.getenv("AGENTS_TOKEN")
    if not token:
        parser.error("Set AGENTS_TOKEN")
    if args.command == "practice":
        uvicorn.run(
            practice.create_app(token), host=args.host, port=8003, access_log=False
        )
        return

    book_token = os.getenv("WARDBOOK_TOKEN")
    if not book_token:
        parser.error("Set WARDBOOK_TOKEN")
    app = web.create_app(
        Path(os.getenv("WARDLINE_DATA", "data")),
        WardBook(os.getenv("WARDBOOK_URL", "http://localhost:8001"), book_token),
        Agents(os.getenv("AGENTS_URL", "http://localhost:8003"), token),
    )
    uvicorn.run(
        app,
        host=args.host,
        port=8002,
        workers=1,
        access_log=False,
        timeout_graceful_shutdown=1,
    )
