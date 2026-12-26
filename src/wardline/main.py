"""Start WardLine programs from the command line."""

import argparse
import os

import uvicorn

from wardline.practice import create_app


def main() -> None:
    """Run the practice program on loopback unless a host is specified."""
    parser = argparse.ArgumentParser(prog="wardline")
    commands = parser.add_subparsers(required=True)
    practice = commands.add_parser("practice")
    practice.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()
    token = os.getenv("AGENTS_TOKEN")
    if not token:
        parser.error("Set AGENTS_TOKEN")
    uvicorn.run(create_app(token), host=args.host, port=8003, access_log=False)
