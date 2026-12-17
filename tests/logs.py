"""Builds activity log events for tests. Standard library and fin_ale only, so it runs in Pyodide."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fin_ale.history import EventKind, PlaybackEvent, PlaybackHistory, YearWindow, load_zone, plain_id
from fin_ale.library import Library, LibraryItem

SAMPLE = Path(__file__).parent / "fixtures" / "activity_log" / "entries.json"
LATER = datetime(2030, 1, 1, tzinfo=UTC)


def sample_events():
    return tuple(PlaybackEvent(
        e["Id"], EventKind.STOP if e["Type"].endswith("Stopped") else EventKind.START,
        datetime.fromisoformat(e["Date"]), plain_id(e["UserId"]), plain_id(e["ItemId"]), e["Name"])
        for e in json.loads(SAMPLE.read_text())["Items"])


def at(text):
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


class Log:
    """Times are minutes after base, or UTC text such as 2026-05-01T20:00."""

    def __init__(self, base="2026-05-01T12:00"):
        self.base, self.events = at(base), []

    def _add(self, kind, when, item, user, device, title, sentence):
        when = at(when) if isinstance(when, str) else self.base + timedelta(minutes=when)
        verb = "is playing" if kind is EventKind.START else "has finished playing"
        self.events.append(PlaybackEvent(
            len(self.events) + 1, kind, when, user, item,
            sentence or f"{user} {verb} {title or item} on {device}"))
        return self

    def start(self, when, item="film", user="ann", device="TV", title=None, sentence=None):
        return self._add(EventKind.START, when, item, user, device, title, sentence)

    def stop(self, when, item="film", user="ann", device="TV", title=None, sentence=None):
        return self._add(EventKind.STOP, when, item, user, device, title, sentence)

    def play(self, when, minutes, item="film", user="ann", device="TV", title=None):
        begin = at(when) if isinstance(when, str) else self.base + timedelta(minutes=when)
        self.start(when, item, user, device, title)
        end = (begin + timedelta(minutes=minutes)).replace(tzinfo=None).isoformat()
        return self.stop(end, item, user, device, title)

    def history(self, year=2026, zone="UTC", since="2020-01-01"):
        window = YearWindow(year, load_zone(zone))
        events = sorted((e for e in self.events if window.read_start <= e.at < window.read_end),
                        key=lambda e: (e.at, e.id))
        return PlaybackHistory(window, tuple(events), at(since))


def movie(id="film", minutes=100, title=None, genres=()):
    return LibraryItem(id, "Movie", title or id, minutes and timedelta(minutes=minutes), tuple(genres))


def series(id, title, genres=()):
    return LibraryItem(id, "Series", title, genres=tuple(genres))


def episode(id, title, series_id, series_title, minutes=40, genres=()):
    return LibraryItem(id, "Episode", title, timedelta(minutes=minutes), tuple(genres),
                       series_id=series_id, series_title=series_title)


def library(*items):
    return Library(items)
