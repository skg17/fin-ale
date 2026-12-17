"""What was played: matches log entries to library items (docs/metrics.md). No network or files."""

import re
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import timedelta
from enum import Enum
from typing import Any

from .history import PlaybackEvent, plain_id

# Jellyfin logs whole sentences. Other languages need their own pattern.
_SENTENCE = re.compile(r".*? (?:is playing|has finished playing) (.*) on (.*)$", re.S)


def read_sentence(description: str) -> tuple[str | None, str | None]:
    """(title, device), or (None, None) if the sentence isn't in a known language."""
    match = _SENTENCE.match(description)
    return (match[1], match[2]) if match else (None, None)


class Kind(Enum):
    MOVIE = "movie"
    EPISODE = "episode"
    OTHER = "other"
    """In the library, but neither: home videos, music videos, live TV."""
    UNKNOWN = "unknown"
    """No longer in the library, and the log doesn't say what it was."""


@dataclass(frozen=True)
class LibraryItem:
    """One item as the library describes it now."""

    id: str
    type: str
    """Jellyfin's own name: Movie, Series, Episode, Video and so on."""
    title: str
    runtime: timedelta | None = None
    genres: tuple[str, ...] = ()
    year: int | None = None
    series_id: str | None = None
    series_title: str | None = None
    season: int | None = None
    number: int | None = None

    @classmethod
    def from_jellyfin(cls, raw: Mapping[str, Any]) -> "LibraryItem":
        """From one entry of Jellyfin's /Items answer. Everything but Id may be absent."""
        ticks = raw.get("RunTimeTicks") or 0  # 100 nanoseconds each
        return cls(
            id=plain_id(raw["Id"]), type=raw.get("Type") or "", title=raw.get("Name") or "",
            runtime=timedelta(microseconds=ticks // 10) if ticks > 0 else None,
            genres=tuple(dict.fromkeys(g for g in raw.get("Genres") or () if g)),
            year=raw.get("ProductionYear"),
            series_id=plain_id(raw.get("SeriesId") or "") or None,
            series_title=raw.get("SeriesName") or None,
            season=raw.get("ParentIndexNumber"), number=raw.get("IndexNumber"))

    @property
    def logged_title(self) -> str:
        """How the activity log writes it."""
        return f"{self.series_title} - {self.title}" if self.series_title else self.title


@dataclass(frozen=True)
class Show:
    key: str
    title: str
    library_id: str | None = None
    genres: tuple[str, ...] = ()


@dataclass(frozen=True)
class Item:
    """Something that was played, whether or not the library still has it."""

    key: str
    kind: Kind
    title: str | None
    runtime: timedelta | None = None
    genres: tuple[str, ...] = ()
    library_id: str | None = None
    year: int | None = None
    show: Show | None = None
    season: int | None = None
    number: int | None = None


class Library:
    """Give it every show and movie, plus each played item that still exists."""

    def __init__(self, items: Iterable[LibraryItem] = ()):
        self._items = {i.id: i for i in sorted(items, key=lambda i: i.id)}
        self._by_title: dict[str, list[LibraryItem]] = defaultdict(list)
        self._shows: dict[str, Show] = {}
        for item in self._items.values():
            if item.type == "Series":
                self._shows[item.id] = Show(item.id, item.title, item.id, item.genres)
            elif item.title:
                self._by_title[item.logged_title].append(item)
        for item in self._items.values():
            if item.series_id and item.series_title and item.series_id not in self._shows:
                self._shows[item.series_id] = Show(item.series_id, item.series_title, item.series_id)
        self._shows_by_title: dict[str, list[Show]] = defaultdict(list)
        for show in self._shows.values():
            self._shows_by_title[show.title].append(show)

    def identify(self, events: Iterable[PlaybackEvent]) -> dict[int, Item]:
        """The item behind each event, by event id. Pass everyone's events, oldest first:
        telling deleted episodes from deleted movies relies on seeing the show's other episodes."""
        keys: dict[int, str] = {}
        titles: dict[str, str | None] = {}
        for e in events:
            title, _ = read_sentence(e.description)
            # With neither id nor title there is nothing to match on, so it stands alone.
            key = keys[e.id] = e.item_id or (f"title:{title}" if title else f"event:{e.id}")
            titles[key] = title or titles.get(key)
        prefixes: dict[str, set[str]] = defaultdict(set)
        for key, title in titles.items():
            if title and " - " in title:
                prefixes[title.split(" - ")[0]].add(key)
        repeated = {prefix for prefix, found in prefixes.items() if len(found) > 1}
        items = {key: self._item(key, title, repeated) for key, title in titles.items()}
        return {event: items[key] for event, key in keys.items()}

    def _item(self, key: str, title: str | None, repeated: set[str]) -> Item:
        if found := self._items.get(key):
            return self._present(found, title)
        # Deleted and added again under a new id.
        same_title = self._by_title.get(title, []) if title else []
        if len(same_title) == 1:
            return self._present(same_title[0], title)
        if not title:
            return Item(key, Kind.UNKNOWN, None)
        if " - " not in title:
            return Item(key, Kind.MOVIE, title)
        show = self._deleted_episode_show(title, repeated)
        if not show:
            return Item(key, Kind.UNKNOWN, title)
        return Item(key, Kind.EPISODE, title[len(show.title) + 3:], genres=show.genres, show=show)

    def _present(self, item: LibraryItem, logged: str | None) -> Item:
        kind = {"Movie": Kind.MOVIE, "Episode": Kind.EPISODE}.get(item.type, Kind.OTHER)
        show, genres = None, item.genres
        if kind is Kind.EPISODE:
            show = self._shows.get(item.series_id or "")
            if not show and item.series_title:
                show = self._show_called(item.series_title)
            genres = (show.genres if show else ()) or genres
        return Item(item.id, kind, item.title or logged, item.runtime, genres, item.id, item.year,
                    show, item.season, item.number)

    def _deleted_episode_show(self, title: str, repeated: set[str]) -> Show | None:
        parts = title.split(" - ")
        # Longest first, for shows with " - " in their own name.
        for size in range(len(parts) - 1, 0, -1):
            name = " - ".join(parts[:size])
            if name in self._shows_by_title:
                return self._show_called(name)
        return self._show_called(parts[0]) if parts[0] in repeated else None

    def _show_called(self, name: str) -> Show:
        shows = self._shows_by_title.get(name, [])
        return shows[0] if len(shows) == 1 else Show(f"title:{name}", name)
