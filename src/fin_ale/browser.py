"""The website's Python side. It runs in the visitor's browser, through Pyodide in a web worker.

Everything it is given, the key included, lives only in that worker's memory."""

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol
from urllib.parse import urlencode

from pydantic import SecretStr

from . import errors
from .activity_log import ActivityLogSource
from .config import Connection
from .history import EventKind, PlaybackHistory, YearWindow, load_zone, plain_id
from .jellyfin import JellyfinClient
from .library import Library
from .library_source import LibrarySource, User
from .recap import build_recap


class Reply(Protocol):
    """What the page's fetch resolves to."""

    status: int
    body: Any  # a Uint8Array
    error: str | None


Fetch = Callable[[str, str], Awaitable[Reply]]
"""Takes the address and the headers as JSON."""
Progress = Callable[[str, int, int], None]
"""Takes the stage, and how much of it is done out of how much."""


class BrowserTransport:
    def __init__(self, fetch: Fetch):
        self._fetch = fetch

    async def get(self, url: str, params: dict[str, Any], headers: dict[str, str]
                  ) -> tuple[int, bytes]:
        reply = await self._fetch(url + ("?" + urlencode(params) if params else ""),
                                  json.dumps(headers))
        if reply.error == "TimeoutError":
            raise errors.ServerTimeout("The server took too long to answer. Try again in a minute.")
        if reply.error == "TooMuchData":
            raise errors.TooMuchData("The server sent far more data than a recap needs, "
                                     "so Fin-ale stopped reading.")
        if reply.error:
            raise errors.BrowserBlocked("Your browser couldn't get an answer from this address.")
        body = reply.body
        return reply.status, body if isinstance(body, bytes) else body.to_bytes()

    async def close(self) -> None:
        pass


@dataclass(frozen=True)
class _Loaded:
    history: PlaybackHistory
    previous: PlaybackHistory | None
    library: Library
    now: datetime


class Session:
    """One visit. The page calls these by name through call()."""

    def __init__(self, fetch: Fetch):
        self._fetch = fetch
        self._client: JellyfinClient | None = None
        self._users: list[User] = []
        self._loaded: _Loaded | None = None

    async def call(self, name: str, arguments: str, progress: Progress) -> str:
        """Run one action and return JSON: {"ok": ...} or {"error": {"kind", "message"}}."""
        actions = {"connect": self.connect, "load": self.load, "recap": self.recap}
        try:
            result = await actions[name](progress=progress, **json.loads(arguments))
        except errors.FinAleError as err:
            return _failure(type(err).__name__, str(err))
        except Exception as err:  # pylint: disable=broad-exception-caught
            # Only its type is shown, because the text could hold viewing history.
            return _failure("Unexpected", f"Fin-ale hit a problem it didn't expect "
                                          f"({type(err).__name__}).")
        return json.dumps({"ok": result})

    async def connect(self, url: str, key: str, progress: Progress) -> dict[str, Any]:
        self._client, self._loaded = None, None
        client = JellyfinClient(Connection(url, SecretStr(key)), BrowserTransport(self._fetch))
        progress("server", 0, 0)
        info = await client.check_server()
        progress("key", 0, 0)
        starts = await ActivityLogSource(client).check_access()
        self._users = await LibrarySource(client).users()
        self._client = client
        return {"server": info.ServerName, "version": info.Version,
                "log_starts": starts.isoformat() if starts else None,
                "users": [{"id": u.id, "name": u.name} for u in self._users]}

    async def load(self, year: int, zone: str, progress: Progress) -> dict[str, Any]:
        """Read a year for everyone. Any person's recap can then be made without the server."""
        if not self._client:
            raise errors.InvalidSettings("Connect to your server first.")
        self._loaded = None
        window, now = YearWindow(year, load_zone(zone)), datetime.now(UTC)
        source = ActivityLogSource(self._client)
        progress("history", 0, 0)
        history = await source.fetch(window)
        previous = None
        before = YearWindow(year - 1, window.zone)
        # Only a finished year is compared, and only if the log covers the year before in full.
        if window.end <= now and history.source_start <= before.start:
            try:
                previous = await source.fetch(before)
            except errors.EmptyHistory:
                pass
        events = history.events + (previous.events if previous else ())
        lookup = await LibrarySource(self._client).fetch(
            events, lambda done, total: progress("library", done, total))
        self._loaded = _Loaded(history, previous, lookup.library, now)
        return {"active": sorted({e.user_id for e in history.in_year if e.kind is EventKind.START})}

    async def recap(self, user: str, progress: Progress) -> dict[str, Any]:
        if not self._loaded:
            raise errors.InvalidSettings("Choose a year first.")
        progress("recap", 0, 0)
        name = next((u.name for u in self._users if u.id == plain_id(user)), None)
        got = self._loaded
        return build_recap(got.history, got.library, user, now=got.now, user_name=name,
                           previous=got.previous).model_dump(mode="json")


def _failure(kind: str, message: str) -> str:
    return json.dumps({"error": {"kind": kind, "message": message}})
