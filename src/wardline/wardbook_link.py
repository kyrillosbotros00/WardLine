"""Read profiles and ticket status through WardBook's MCP server."""

import asyncio
import logging
import re
from dataclasses import dataclass

import httpx2
from mcp import Client, MCPError
from mcp.client.streamable_http import streamable_http_client

_PATH = "/platform/mcp/v1/platform/sobject-mutations"
_PROFILE = "SELECT AccountId, Account.Name, Account.Site, Version__c FROM Asset WHERE "
_log = logging.getLogger(__name__)

# MCP traces include query text and HTTP traces can include rejected bearer headers.
# Uvicorn resets logger.disabled at startup but preserves these filters.
for _logger in (
    "mcp.client.streamable_http",
    "mcp.shared.jsonrpc_dispatcher",
    "httpcore2.http11",
):
    logging.getLogger(_logger).addFilter(lambda record: False)


class WardBookDown(Exception):
    """WardBook could not complete a read."""


@dataclass(frozen=True)
class Profile:
    """The current details for one installed product."""

    account_id: str
    customer: str
    branch: str
    version: str | None


def _literal(value: str) -> str:
    """Quote a SOQL string after matching WardBook's whitespace rules."""
    value = " ".join(value.split()).replace("\\", "\\\\").replace("'", "\\'")
    return f"'{value}'"


class WardBook:
    """Open a fresh authenticated connection for each read."""

    def __init__(self, url: str, token: str, timeout: float = 5):
        """Use the web address and live-chat token from settings."""
        self._url = url.rstrip("/") + _PATH
        self._headers = {"Authorization": f"Bearer {token}"}
        self._timeout = timeout

    async def _query(self, query: str) -> list[dict]:
        """Limit the whole exchange and log only the underlying error type."""
        try:
            async with (
                asyncio.timeout(self._timeout),
                httpx2.AsyncClient(
                    headers=self._headers, timeout=self._timeout
                ) as http,
                Client(streamable_http_client(self._url, http_client=http)) as client,
            ):
                reply = await client.call_tool("soqlQuery", {"query": query})
        except (ExceptionGroup, TimeoutError, httpx2.HTTPError, MCPError) as error:
            while isinstance(error, ExceptionGroup):
                error = error.exceptions[0]
            _log.warning("WardBook: %s", type(error).__name__)
            raise WardBookDown from None
        if reply.is_error or reply.structured_content is None:
            _log.warning("WardBook: ToolError")
            raise WardBookDown
        return reply.structured_content["records"]

    async def places(self) -> dict[str, dict[str, list[str]]]:
        """Group installed products by customer and branch for sign-up."""
        rows = await self._query(
            "SELECT Account.Name, Account.Site, Product__c FROM Asset"
        )
        places = {}
        for row in rows:
            account = row["Account"]
            branches = places.setdefault(account["Name"], {})
            branches.setdefault(account["Site"], []).append(row["Product__c"])
        return places

    async def _profile(self, where: str, product: str) -> Profile | None:
        """Read the branch and version only if the product is installed."""
        rows = await self._query(
            f"{_PROFILE}{where} AND Product__c={_literal(product)}"
        )
        if not rows:
            return None
        row = rows[0]
        account = row["Account"]
        return Profile(
            row["AccountId"], account["Name"], account["Site"], row["Version__c"]
        )

    async def confirm(self, customer: str, branch: str, product: str) -> Profile | None:
        """Check the submitted customer, branch and product together."""
        where = f"Account.Name={_literal(customer)} AND Account.Site={_literal(branch)}"
        return await self._profile(where, product)

    async def current(self, account_id: str, product: str) -> Profile | None:
        """Refresh a stored account by its stable profile id."""
        if not re.fullmatch("[a-zA-Z0-9]{18}", account_id):
            return None
        return await self._profile(f"AccountId='{account_id}'", product)

    async def ticket_status(self, number: str) -> str | None:
        """Return the current status of a known eight-digit ticket."""
        if not re.fullmatch("[0-9]{8}", number):
            return None
        rows = await self._query(f"SELECT Status FROM Case WHERE CaseNumber='{number}'")
        return rows[0]["Status"] if rows else None
