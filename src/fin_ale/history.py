"""Playback history, independent of where it was read from."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import Enum
from typing import Protocol
from zoneinfo import ZoneInfo

from .errors import InvalidSettings


def load_zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (OSError, ValueError, KeyError):  # ZoneInfoNotFoundError is a KeyError
        raise InvalidSettings(
            "Unknown time zone. Use a name like America/New_York or Europe/London.") from None


def plain_id(value: str) -> str:
    """One spelling for Jellyfin's ids. An all-zero id means there isn't one."""
    plain = value.replace("-", "").lower()
    return plain if plain.strip("0") else ""


@dataclass(frozen=True)
class YearWindow:
    """One calendar year in a named time zone."""

    year: int
    zone: ZoneInfo

    def __post_init__(self):
        if not 2000 <= self.year <= 9000:
            raise InvalidSettings("Choose a year from 2000 onwards.")

    @property
    def start(self) -> datetime:
        return datetime(self.year, 1, 1, tzinfo=self.zone).astimezone(UTC)

    @property
    def end(self) -> datetime:
        """The first moment after the year."""
        return datetime(self.year + 1, 1, 1, tzinfo=self.zone).astimezone(UTC)

    # One extra day either side, for plays that cross New Year (docs/metrics.md, rule 9).
    @property
    def read_start(self) -> datetime:
        return self.start - timedelta(days=1)

    @property
    def read_end(self) -> datetime:
        return self.end + timedelta(days=1)


class EventKind(Enum):
    START = "start"
    STOP = "stop"


@dataclass(frozen=True)
class PlaybackEvent:
    id: int
    kind: EventKind
    at: datetime
    """Always UTC."""
    user_id: str
    item_id: str | None
    description: str
    """Jellyfin's sentence, in the server's language. The only record of title and device."""


@dataclass(frozen=True)
class PlaybackHistory:
    window: YearWindow
    events: tuple[PlaybackEvent, ...]
    """Oldest first, including the extra day either side of the year."""
    source_start: datetime
    """When the source's own records begin, for spotting a partly covered year."""

    @property
    def in_year(self) -> tuple[PlaybackEvent, ...]:
        return tuple(e for e in self.events if self.window.start <= e.at < self.window.end)

    @property
    def covers_year_start(self) -> bool:
        return self.source_start <= self.window.start


class PlaybackSource(Protocol):
    """What each history source provides. Playback Reporting would be a second one."""

    async def fetch(self, window: YearWindow) -> PlaybackHistory: ...
