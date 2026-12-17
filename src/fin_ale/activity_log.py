"""Reads playback history from Jellyfin's activity log. No plugin needed."""

from datetime import UTC, datetime
from typing import Any, TypeVar

from pydantic import BaseModel, Field, ValidationError

from .errors import EmptyHistory, InvalidResponse
from .history import EventKind, PlaybackEvent, PlaybackHistory, YearWindow
from .jellyfin import JellyfinClient

T = TypeVar("T", bound=BaseModel)

PATH = "/System/ActivityLog/Entries"
PAGE_SIZE = 1000
# Music is left out of recaps (docs/metrics.md).
KINDS = {"VideoPlayback": EventKind.START, "VideoPlaybackStopped": EventKind.STOP}


class _Identified(BaseModel):
    Id: int


class _Dated(BaseModel):
    Date: datetime

    def utc(self) -> datetime:
        return (self.Date if self.Date.tzinfo else self.Date.replace(tzinfo=UTC)).astimezone(UTC)


class _Entry(_Identified, _Dated):
    Type: str
    UserId: str
    ItemId: str | None = None
    Name: str

    def to_event(self) -> PlaybackEvent:
        return PlaybackEvent(
            id=self.Id, kind=KINDS[self.Type], at=self.utc(),
            user_id=_plain_id(self.UserId), item_id=_plain_id(self.ItemId or "") or None,
            description=self.Name)


class _Page(BaseModel):
    Items: list[dict[str, Any]]
    TotalRecordCount: int = Field(ge=0)


class ActivityLogSource:
    def __init__(self, client: JellyfinClient, page_size: int = PAGE_SIZE):
        self._client, self._page_size = client, page_size

    async def check_access(self) -> datetime | None:
        """Confirm the key can read the log. Returns its oldest date, or None if it is empty."""
        total = (await self._page(limit=1)).TotalRecordCount
        if not total:
            return None
        # Newest first is the default on every version, and older ones can't sort.
        oldest = (await self._page(startIndex=total - 1, limit=1)).Items
        return _parse(_Dated, oldest[0]).utc() if oldest else None

    async def fetch(self, window: YearWindow) -> PlaybackHistory:
        source_start = await self.check_access()
        if source_start is None:
            raise EmptyHistory("Jellyfin's activity log is empty. It fills up as people watch, "
                               "so try again later.")
        events = await self._events(window)
        history = PlaybackHistory(window, events, source_start)
        if not history.in_year:
            raise EmptyHistory(
                f"No video playback found in {window.year}. This server's activity log "
                f"starts on {source_start.astimezone(window.zone):%Y-%m-%d}.")
        return history

    async def _events(self, window: YearWindow) -> tuple[PlaybackEvent, ...]:
        # Jellyfin before 12.0 ignores everything here except startIndex, limit and minDate,
        # so the type and end date are checked again below.
        query = {"minDate": _utc_text(window.read_start), "maxDate": _utc_text(window.read_end),
                 "type": "VideoPlayback", "sortBy": "DateCreated", "sortOrder": "Ascending"}
        raw: dict[Any, dict[str, Any]] = {}
        start, expected = 0, None
        while True:
            page = await self._page(**query, startIndex=start, limit=self._page_size)
            # Entries added while reading can repeat across pages, so key them by id.
            raw.update({_parse(_Identified, item).Id: item for item in page.Items})
            start += len(page.Items)
            expected = page.TotalRecordCount if expected is None else min(
                expected, page.TotalRecordCount)
            if not page.Items or start >= page.TotalRecordCount:
                break
        if len(raw) < expected:
            raise InvalidResponse("Jellyfin returned only part of the activity log. "
                                  "It may have changed while being read, so try again.")
        events = [_parse(_Entry, item).to_event() for item in raw.values()
                  if item.get("Type") in KINDS]
        return tuple(sorted((e for e in events if window.read_start <= e.at < window.read_end),
                            key=lambda e: (e.at, e.id)))

    async def _page(self, **params: Any) -> _Page:
        body = await self._client.get(PATH, params)
        try:
            return _Page.model_validate_json(body)
        except ValidationError:
            failure = _unexpected()
        raise failure


def _parse(model: type[T], item: dict[str, Any]) -> T:
    try:
        return model.model_validate(item)
    except ValidationError as err:
        field = ".".join(map(str, err.errors()[0]["loc"]))
    # Pydantic's own message repeats the value, which is someone's viewing history.
    raise _unexpected(field)


def _unexpected(field: str = "") -> InvalidResponse:
    detail = f" The problem is in the {field} field." if field else ""
    return InvalidResponse(f"Jellyfin's activity log came back in an unexpected format.{detail}")


def _plain_id(value: str) -> str:
    plain = value.replace("-", "").lower()
    return plain if plain.strip("0") else ""


def _utc_text(when: datetime) -> str:
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")
