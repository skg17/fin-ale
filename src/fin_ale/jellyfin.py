"""Read-only Jellyfin client. It sends GET requests and nothing else."""

import re
import ssl
from typing import Any

import httpx
from pydantic import BaseModel, ValidationError

from . import errors
from .config import Connection

# The first release whose playback entries are known to carry an item id.
MINIMUM_VERSION = (10, 9)


class ServerInfo(BaseModel):
    ServerName: str = ""
    Version: str
    ProductName: str


class JellyfinClient:
    """Use as an async context manager. Call check_server before anything that needs the key."""

    def __init__(self, connection: Connection):
        self._key = connection.api_key
        self._http = httpx.AsyncClient(
            base_url=connection.url,
            verify=connection.tls(),
            timeout=httpx.Timeout(connection.timeout, connect=min(10, connection.timeout)),
            # Either of these could hand the key to a host the user did not name.
            follow_redirects=False,
            trust_env=False,
            headers={"Accept": "application/json"},
        )

    async def __aenter__(self) -> "JellyfinClient":
        return self

    async def __aexit__(self, *_: object) -> None:
        await self._http.aclose()

    async def check_server(self) -> ServerInfo:
        """Confirm this is a supported Jellyfin server, without sending the key."""
        response = await self._send("/System/Info/Public")
        not_jellyfin = errors.NotJellyfin("This address answered, but it isn't a Jellyfin server.")
        if 400 <= response.status_code < 500:
            raise not_jellyfin
        _check_status(response)
        try:
            info = ServerInfo.model_validate_json(response.content)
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
        response = await self._send(
            path, params, {"Authorization": f'MediaBrowser Token="{self._key.get_secret_value()}"'})
        _check_status(response)
        return response.content

    async def _send(self, path: str, params: dict[str, Any] | None = None,
                    headers: dict[str, str] | None = None) -> httpx.Response:
        try:
            return await self._http.get(path, params=params, headers=headers)
        except httpx.RequestError as err:
            failure = _explain(err)
        # Raised outside the handler, so httpx's error and its request headers are not attached.
        raise failure


def _explain(err: httpx.RequestError) -> errors.FinAleError:
    if isinstance(err, httpx.TimeoutException):
        return errors.ServerTimeout("The server took too long to answer. Check the address, "
                                    "or allow more time.")
    cause: BaseException | None = err
    while cause:
        if isinstance(cause, ssl.SSLCertVerificationError):
            return errors.CertificateProblem(
                "The server's certificate isn't trusted. If it comes from your own certificate "
                "authority, give Fin-ale that CA file.")
        if isinstance(cause, ssl.SSLError):
            return errors.CertificateProblem(
                "Could not make a secure connection. Check whether the address should start "
                "with http:// instead of https://.")
        cause = cause.__cause__ or cause.__context__
    return errors.ServerUnreachable("Can't reach the server at this address. "
                                    "Check the URL, the port and your network.")


def _check_status(response: httpx.Response) -> None:
    status = response.status_code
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
