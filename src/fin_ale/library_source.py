"""Reads people and library details from Jellyfin, for everything the activity log leaves out."""

import asyncio
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any, TypeVar

from pydantic import BaseModel, Field, RootModel, ValidationError

from .errors import InvalidResponse
from .history import PlaybackEvent, plain_id
from .jellyfin import JellyfinClient
from .library import Library, LibraryItem

M = TypeVar("M", bound=BaseModel)

# Ids go in the address, so a batch must stay well below the length that proxies accept.
BATCH_SIZE = 40
PAGE_SIZE = 500
AT_ONCE = 4  # requests in flight, to go easy on small home servers
_DETAILS = {"fields": "Genres", "enableUserData": "false", "enableImages": "false"}


@dataclass(frozen=True)
class User:
    id: str
    name: str


@dataclass(frozen=True)
class LibraryLookup:
    library: Library
    asked: int
    """Different items in the history."""
    found: int
    """How many of those the library still has."""


class _User(BaseModel):
    Id: str
    Name: str


class _Users(RootModel[list[_User]]):
    pass


class _Item(BaseModel):
    """The fields LibraryItem.from_jellyfin reads, checked."""

    Id: str
    Type: str | None = None
    Name: str | None = None
    RunTimeTicks: int | None = None
    Genres: list[str] | None = None
    ProductionYear: int | None = None
    SeriesId: str | None = None
    SeriesName: str | None = None
    ParentIndexNumber: int | None = None
    IndexNumber: int | None = None


class _Page(BaseModel):
    Items: list[_Item]
    TotalRecordCount: int = Field(default=0, ge=0)


class LibrarySource:
    def __init__(self, client: JellyfinClient, batch_size: int = BATCH_SIZE,
                 page_size: int = PAGE_SIZE):
        self._client, self._batch_size, self._page_size = client, batch_size, page_size

    async def users(self) -> list[User]:
        users = _parse(_Users, await self._client.get("/Users")).root
        return sorted((User(plain_id(u.Id), u.Name) for u in users), key=lambda u: u.name.casefold())

    async def fetch(self, events: Iterable[PlaybackEvent],
                    progress: Callable[[int, int], None] = lambda done, total: None) -> LibraryLookup:
        """Every show and movie, plus each played item that still exists. Progress counts the
        played items. Pass the events of every year that the recap will use."""
        wanted = sorted({e.item_id for e in events if e.item_id})
        items: dict[str, LibraryItem] = {}
        done = 0
        limit = asyncio.Semaphore(AT_ONCE)

        async def look_up(ids: list[str]) -> None:
            nonlocal done
            async with limit:
                page = await self._page({"ids": ",".join(ids)})
            # Without a single id it recognises, Jellyfin lists its top folders instead.
            items.update({i.id: i for i in map(_item, page.Items) if i.id in ids})
            done += len(ids)
            progress(done, len(wanted))

        async def titles() -> None:
            async with limit:
                everything = await self._shows_and_movies()
            for item in everything:
                items.setdefault(item.id, item)

        progress(0, len(wanted))
        try:
            async with asyncio.TaskGroup() as tasks:
                tasks.create_task(titles())
                for start in range(0, len(wanted), self._batch_size):
                    tasks.create_task(look_up(wanted[start:start + self._batch_size]))
        except ExceptionGroup as group:
            failure = group.exceptions[0]
        else:
            return LibraryLookup(Library(items.values()), len(wanted),
                                 sum(i in items for i in wanted))
        raise failure

    async def _shows_and_movies(self) -> list[LibraryItem]:
        """Deleted and re-added items are matched to these by title."""
        out: list[LibraryItem] = []
        while True:
            page = await self._page({
                "recursive": "true", "includeItemTypes": "Series,Movie", "sortBy": "SortName",
                "startIndex": len(out), "limit": self._page_size})
            out += map(_item, page.Items)
            if not page.Items or len(out) >= page.TotalRecordCount:
                return out

    async def _page(self, params: dict[str, Any]) -> _Page:
        return _parse(_Page, await self._client.get("/Items", {**params, **_DETAILS}))


def _item(raw: _Item) -> LibraryItem:
    return LibraryItem.from_jellyfin(raw.model_dump())


def _parse(model: type[M], body: bytes) -> M:
    try:
        return model.model_validate_json(body)
    except ValidationError:
        failure = InvalidResponse("Jellyfin's library details came back in an unexpected format.")
    # Raised outside the handler, because pydantic's message repeats the server's data.
    raise failure
