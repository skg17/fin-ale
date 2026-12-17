"""Read-only Jellyfin client. It sends GET requests and nothing else."""

import re
from typing import Any, Protocol

from pydantic import BaseModel, ValidationError

from . import errors
from .config import Connection

# The first release whose playback entries are known to carry an item id.
MINIMUM_VERSION = (10, 9)


class ServerInfo(BaseModel):
    ServerName: str = ""
    Version: str
    ProductName: str


class Transport(Protocol):
    """Sends one GET. It must never follow redirects or use cookies, because either could hand
    the key to a host the user did not name. Failures are raised as FinAleError."""

    async def get(self, url: str, params: dict[str, Any], headers: dict[str, str]
                  ) -> tuple[int, bytes]: ...

    async def close(self) -> None: ...


class JellyfinClient:
    """Use as an async context manager. Call check_server before anything that needs the key."""

    def __init__(self, connection: Connection, transport: Transport | None = None):
        if transport is None:
            from .httpx_transport import HttpxTransport  # not available in the browser
            transport = HttpxTransport(connection)
        self._url, self._key, self._transport = connection.url, connection.api_key, transport

    async def __aenter__(self) -> "JellyfinClient":
        return self

    async def __aexit__(self, *_: object) -> None:
        await self._transport.close()

    async def check_server(self) -> ServerInfo:
        """Confirm this is a supported Jellyfin server, without sending the key."""
        status, body = await self._send("/System/Info/Public")
        not_jellyfin = errors.NotJellyfin("This address answered, but it isn't a Jellyfin server.")
        if 400 <= status < 500:
            raise not_jellyfin
        _check_status(status)
        try:
            info = ServerInfo.model_validate_json(body)
        except ValidationError:
            raise not_jellyfin from None
        if "jellyfin" not in info.ProductName.lower():
            raise not_jellyfin
        version = re.match(r"(\d{1,6})\.(\d{1,6})", info.Version)
        if not version:
            raise errors.InvalidResponse("Jellyfin reported a version Fin-ale can't read.")
        if tuple(map(int, version.groups())) < MINIMUM_VERSION:
            needed = ".".join(map(str, MINIMUM_VERSION))
            raise errors.UnsupportedVersion(
                f"Fin-ale needs Jellyfin {needed} or later. Your server runs {version[0]}.")
        return info

    async def get(self, path: str, params: dict[str, Any] | None = None) -> bytes:
        """Return the body of an authenticated GET."""
        status, body = await self._send(
            path, params, {"Authorization": f'MediaBrowser Token="{self._key.get_secret_value()}"'})
        _check_status(status)
        return body

    async def _send(self, path: str, params: dict[str, Any] | None = None,
                    headers: dict[str, str] | None = None) -> tuple[int, bytes]:
        return await self._transport.get(
            self._url + path, params or {}, {"Accept": "application/json", **(headers or {})})


def _check_status(status: int) -> None:
    if status == 200:
        return
    if 300 <= status < 400:
        raise errors.Redirected("The server redirected to another address. Fin-ale doesn't follow "
                                "redirects, to protect your key. Use the final address instead.")
    if status == 401:
        raise errors.InvalidApiKey("Jellyfin didn't accept this API key.")
    if status == 403:
        raise errors.NotAdmin("This key can't read the activity log. Fin-ale needs an admin API key.")
    if status == 503:
        raise errors.ServerFailure("Jellyfin is starting up or busy. Try again in a minute.")
    raise errors.ServerFailure(f"The server answered with an error (HTTP {status}).")
