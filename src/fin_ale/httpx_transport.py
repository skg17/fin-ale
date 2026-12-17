"""Sends requests with httpx, for the command line. The website uses the browser's fetch instead."""

import ssl
from http.cookiejar import CookieJar, DefaultCookiePolicy
from typing import Any

import httpx

from . import errors
from .config import Connection


class HttpxTransport:
    def __init__(self, connection: Connection):
        self._http = httpx.AsyncClient(
            verify=connection.tls(),
            timeout=httpx.Timeout(connection.timeout, connect=min(10, connection.timeout)),
            # Either of these could hand the key to a host the user did not name.
            follow_redirects=False,
            trust_env=False,
            cookies=CookieJar(DefaultCookiePolicy(allowed_domains=[])),  # keeps none
        )

    async def get(self, url: str, params: dict[str, Any], headers: dict[str, str]
                  ) -> tuple[int, bytes]:
        try:
            response = await self._http.get(url, params=params, headers=headers)
            return response.status_code, response.content
        except httpx.InvalidURL:
            failure = errors.InvalidSettings("The server address is not a valid URL.")
        except httpx.RequestError as err:
            failure = _explain(err)
        # Raised outside the handler, so httpx's error and its request headers are not attached.
        raise failure

    async def close(self) -> None:
        await self._http.aclose()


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
