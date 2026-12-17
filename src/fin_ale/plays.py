"""Turns log entries into plays with estimated watch time.

Follows the numbered counting rules in docs/metrics.md. No network, files or clock."""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from .history import EventKind, PlaybackEvent
from .library import Item, Library, read_sentence

RESTART_GAP = timedelta(minutes=30)
TOO_SHORT = timedelta(minutes=2)
UNKNOWN_RUNTIME_LIMIT = timedelta(hours=4)
FINISHED = 0.9

Span = tuple[datetime, datetime]


@dataclass(frozen=True)
class Session:
    """One start entry, and where it ended if that can be told."""

    user_id: str
    item: Item
    start: datetime
    end: datetime | None
    finished: bool
    """Stopped at 90% of the runtime or later, so the next start is a rewatch."""
    ended_by_restart: bool
    """The only sign of an end is the same item starting again."""


@dataclass(frozen=True)
class Play:
    user_id: str
    item: Item
    start: datetime
    spans: tuple[Span, ...] | None
    """The stretches that count as watched, oldest first and never overlapping.
    None if no session had a usable end."""

    @property
    def watched(self) -> timedelta | None:
        if self.spans is None:
            return None
        return sum((end - start for start, end in self.spans), timedelta())


def find_plays(events: Iterable[PlaybackEvent], library: Library, now: datetime) -> list[Play]:
    """Everyone's plays, oldest first, without the ones too short to count."""
    plays = [_to_play(group) for group in _merge(find_sessions(events, library, now))]
    return [p for p in plays if p.watched is None or p.watched >= TOO_SHORT]


def find_sessions(events: Iterable[PlaybackEvent], library: Library, now: datetime) -> list[Session]:
    """Rules 1 to 4. An item still playing is counted up to now."""
    ordered = sorted({e.id: e for e in events}.values(), key=lambda e: (e.at, e.id))
    if ordered:
        now = max(now, ordered[-1].at)  # the caller's clock may run behind the server's
    items = library.identify(ordered)
    sessions = []
    next_stop: dict[tuple, datetime] = {}
    next_on_device: dict[tuple, datetime] = {}
    next_of_item: dict[tuple, datetime] = {}
    # Newest first, so the dictionaries always hold what came next.
    for e in reversed(ordered):
        item, (_, device) = items[e.id], read_sentence(e.description)
        this_stop, this_item = (e.user_id, item.key, device), (e.user_id, item.key)
        if e.kind is EventKind.STOP:
            next_stop[this_stop] = e.at
            continue
        stop, restart = next_stop.get(this_stop), next_of_item.get(this_item)
        moved_on = next_on_device.get((e.user_id, device)) if device else None
        finish = min(e.at + item.runtime, now) if item.runtime else None
        end = min((t for t in (stop, restart, moved_on, finish) if t), default=None)
        if end and not item.runtime and end - e.at > UNKNOWN_RUNTIME_LIMIT:
            end = None
        # A stop after the runtime still shows it was finished, unless it belongs to a later start.
        own_stop = stop if stop and all(t is None or stop <= t for t in (restart, moved_on)) else None
        sessions.append(Session(
            e.user_id, item, e.at, end,
            finished=bool(own_stop and item.runtime and own_stop - e.at >= FINISHED * item.runtime),
            ended_by_restart=end is not None and end == restart and end != stop))
        next_of_item[this_item] = e.at
        if device:
            next_on_device[e.user_id, device] = e.at
    return sessions[::-1]


def _merge(sessions: Iterable[Session]) -> list[list[Session]]:
    """Rules 5 and 6."""
    plays: list[list[Session]] = []
    latest: dict[tuple[str, str], list[Session]] = {}
    for s in sessions:
        key = (s.user_id, s.item.key)
        play = latest.get(key)
        if play and _is_restart(play[-1], s):
            play.append(s)
        else:
            play = latest[key] = [s]
            plays.append(play)
    return plays


def _is_restart(old: Session, new: Session) -> bool:
    if old.finished:
        return False
    unsure = old.end is None or (old.ended_by_restart and not old.item.runtime)
    return new.start - (old.start if unsure else old.end) <= RESTART_GAP


def _to_play(sessions: list[Session]) -> Play:
    """Rule 7. When the runtime cap applies, the earliest viewing is what counts."""
    first = sessions[0]
    if all(s.end is None for s in sessions):
        return Play(first.user_id, first.item, first.start, None)
    spans: list[Span] = []
    left = first.item.runtime
    reached = first.start
    for s in sessions:
        if s.end is None:
            continue
        start, end = max(s.start, reached), s.end
        if left is not None:
            end = min(end, start + left)
        if end <= start:
            continue
        spans.append((start, end))
        reached = end
        if left is not None:
            left -= end - start
    return Play(first.user_id, first.item, first.start, tuple(spans))


def split_by_hour(play: Play, zone: ZoneInfo) -> Iterator[tuple[datetime, timedelta]]:
    """Watch time cut at each local clock hour, so also at midnight and New Year (rule 9).
    Yields the local time each piece begins, and its length."""
    for start, end in play.spans or ():
        while start < end:
            local = start.astimezone(zone)
            into_hour = timedelta(minutes=local.minute, seconds=local.second,
                                  microseconds=local.microsecond)
            # Stepping in UTC keeps this right when the clocks change.
            stop = min(end, start + timedelta(hours=1) - into_hour)
            yield local, stop - start
            start = stop
