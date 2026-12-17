"""One person's year as plain data, ready for any interface.

build_recap is a pure function: the same input always gives the same Recap. The definitions are in
docs/metrics.md, and every field is described in docs/recap-data.md."""

from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from fractions import Fraction
from typing import Literal

from pydantic import BaseModel, ConfigDict

from .errors import InvalidSettings
from .history import PlaybackHistory, YearWindow, plain_id
from .library import Item, Kind, Library
from .plays import Play, find_plays, split_by_hour

SCHEMA_VERSION = 1
TOP = 5
FEWEST_PLAYS = 5
LEAST_GENRE_COVERAGE = 0.25
LEAST_TO_COMPARE = timedelta(hours=1)
SPACE_STATION_LAP = timedelta(minutes=90)
MOON_TRIP = timedelta(hours=195.3)
LEAST_FOR_MOON = timedelta(hours=98)

Missing = Literal["no_plays", "too_few_plays", "no_watch_time", "none_watched", "no_repeats",
                  "few_genres", "under_one_hour"]
Note = Literal["log_starts_late", "year_not_over", "plays_without_time", "unknown_items",
               "month_partly_covered", "some_without_genres"]


class _Data(BaseModel):
    model_config = ConfigDict(frozen=True)


class Person(_Data):
    id: str
    name: str | None


class Period(_Data):
    first_day: date
    last_day: date
    log_starts: date
    complete: bool
    so_far: bool


class Household(_Data):
    people: int
    plays: int
    plays_with_time: int
    watch_seconds: int | None
    person_share: float | None


class Movie(_Data):
    item_id: str | None
    title: str
    year: int | None
    plays: int
    watch_seconds: int | None
    in_library: bool


class TopShow(_Data):
    series_id: str | None
    title: str
    episodes: int
    plays: int
    watch_seconds: int | None
    in_library: bool


class Episode(_Data):
    item_id: str | None
    series_id: str | None
    title: str
    show: str | None
    season: int | None
    number: int | None
    plays: int
    watch_seconds: int | None
    in_library: bool


class Month(_Data):
    month: int
    plays: int
    watch_seconds: int
    coverage: Literal["full", "partial", "none"]


class BusiestMonth(_Data):
    month: int
    watch_seconds: int


class BusiestDate(_Data):
    date: date
    watch_seconds: int


class BusiestWeekday(_Data):
    weekday: int
    watch_seconds: int


class BusiestHour(_Data):
    hour: int
    watch_seconds: int


class Genre(_Data):
    name: str
    share: float
    watch_seconds: int


class Comparison(_Data):
    kind: Literal["last_year", "days_non_stop", "moon_trips", "space_station_laps"]
    value: float


class Flag(_Data):
    estimated: bool
    missing: Missing | None = None
    notes: list[Note] = []


class Recap(_Data):
    schema_version: int
    year: int
    time_zone: str
    person: Person
    period: Period
    plays: int
    plays_with_time: int
    unknown_plays: int
    watch_seconds: int | None
    household: Household
    top_movies: list[Movie]
    top_shows: list[TopShow]
    top_episodes: list[Episode]
    months: list[Month]
    busiest_month: BusiestMonth | None
    busiest_date: BusiestDate | None
    weekday_seconds: list[int]
    busiest_weekday: BusiestWeekday | None
    hour_seconds: list[int]
    busiest_hour: BusiestHour | None
    genre_coverage: float | None
    top_genres: list[Genre]
    comparisons: list[Comparison]
    flags: dict[str, Flag]


def build_recap(history: PlaybackHistory, library: Library, user_id: str, *, now: datetime,
                user_name: str | None = None, previous: PlaybackHistory | None = None) -> Recap:
    """history holds everyone's events, for the household total. now needs a time zone.
    previous is the year before, in the same time zone, for the comparison with last year."""
    window, user = history.window, plain_id(user_id)
    now = max([now, *(e.at for e in history.events[-1:])])
    if now <= window.start:
        raise InvalidSettings("That year hasn't started yet.")
    if previous and previous.window != YearWindow(window.year - 1, window.zone):
        raise ValueError("previous must be the year before, in the same time zone")

    everyone = find_plays(history.events, library, now)
    all_years = _Tally.of(everyone, window)
    mine = _Tally.of((p for p in everyone if p.user_id == user), window)
    period = _period(history, now)
    months = _months(mine, window, max(window.start, history.source_start), min(window.end, now))

    movies = mine.grouped(lambda i: i.key if i.kind is Kind.MOVIE and i.title else None)
    episodes = mine.grouped(lambda i: i.key if i.kind is Kind.EPISODE else None)
    shows = mine.grouped(lambda i: i.show.key if i.kind is Kind.EPISODE and i.show else None)
    unknown = mine.grouped(lambda i: "unknown" if i.kind is Kind.UNKNOWN else None)
    unknown_plays = sum(g.plays for g in unknown)
    coverage, genres = _genres(mine)

    few: Missing | None = ("no_plays" if not mine.plays else
                           "too_few_plays" if mine.plays < FEWEST_PLAYS else None)
    no_time: Missing | None = few or (None if mine.watched else "no_watch_time")
    missing: dict[str, Missing | None] = {
        "plays": None,
        "watch_seconds": "no_watch_time" if mine.seconds is None else None,
        "household": "no_watch_time" if all_years.seconds is None else None,
        "top_movies": few or (None if any(g.plays for g in movies) else "none_watched"),
        "top_shows": few or (None if shows else "none_watched"),
        "top_episodes": few or ("none_watched" if not any(g.plays for g in episodes) else
                                None if any(g.plays > 1 for g in episodes) else "no_repeats"),
        **dict.fromkeys(("months", "busiest_month", "busiest_date", "weekday_seconds",
                         "busiest_weekday", "hour_seconds", "busiest_hour"), no_time),
        "top_genres": no_time or ("few_genres" if coverage < LEAST_GENRE_COVERAGE else None),
        "comparisons": no_time or ("under_one_hour" if mine.watched < LEAST_TO_COMPARE else None),
    }

    def shown(name: str) -> bool:
        return missing[name] is None

    busiest_month = _busiest(mine.by_month, range(1, 13))
    busiest_date = _busiest(mine.by_date, sorted(mine.by_date))
    busiest_weekday = _busiest(mine.by_weekday, range(1, 8))
    busiest_hour = _busiest(mine.by_hour, range(24))

    general: list[Note] = []
    if not history.covers_year_start:
        general.append("log_starts_late")
    if period.so_far:
        general.append("year_not_over")

    def notes(name: str) -> list[Note]:
        out = list(general)
        tally = all_years if name == "household" else mine
        if name != "plays" and tally.timed < tally.plays:
            out.append("plays_without_time")
        if name.startswith("top_") and unknown_plays:
            out.append("unknown_items")
        if (name == "busiest_month" and shown(name)
                and months[busiest_month - 1].coverage != "full"):
            out.append("month_partly_covered")
        if name == "top_genres" and mine.watched and coverage < 1:
            out.append("some_without_genres")
        return out

    return Recap(
        schema_version=SCHEMA_VERSION, year=window.year, time_zone=window.zone.key,
        person=Person(id=user, name=user_name), period=period,
        plays=mine.plays, plays_with_time=mine.timed, unknown_plays=unknown_plays,
        watch_seconds=mine.seconds,
        household=Household(
            people=len(all_years.people), plays=all_years.plays, plays_with_time=all_years.timed,
            watch_seconds=all_years.seconds,
            person_share=_share(mine.watched, all_years.watched) if all_years.watched else None),
        top_movies=_top_movies(movies) if shown("top_movies") else [],
        top_shows=_top_shows(shows) if shown("top_shows") else [],
        top_episodes=_top_episodes(episodes) if shown("top_episodes") else [],
        months=months if shown("months") else [],
        busiest_month=BusiestMonth(
            month=busiest_month, watch_seconds=_seconds(mine.by_month[busiest_month]),
        ) if shown("busiest_month") else None,
        busiest_date=BusiestDate(
            date=busiest_date, watch_seconds=_seconds(mine.by_date[busiest_date]),
        ) if shown("busiest_date") else None,
        weekday_seconds=[_seconds(mine.by_weekday[d]) for d in range(1, 8)]
        if shown("weekday_seconds") else [],
        busiest_weekday=BusiestWeekday(
            weekday=busiest_weekday, watch_seconds=_seconds(mine.by_weekday[busiest_weekday]),
        ) if shown("busiest_weekday") else None,
        hour_seconds=[_seconds(mine.by_hour[h]) for h in range(24)]
        if shown("hour_seconds") else [],
        busiest_hour=BusiestHour(
            hour=busiest_hour, watch_seconds=_seconds(mine.by_hour[busiest_hour]),
        ) if shown("busiest_hour") else None,
        genre_coverage=round(float(coverage), 4) if not no_time else None,
        top_genres=genres if shown("top_genres") else [],
        comparisons=_comparisons(mine.watched, _last_year(previous, library, user, now, period))
        if shown("comparisons") else [],
        flags={name: Flag(estimated=name != "plays", missing=reason, notes=notes(name))
               for name, reason in missing.items()})


@dataclass
class _Group:
    """The plays of one movie, episode or show within the year."""

    items: dict[str, Item] = field(default_factory=dict)
    plays: int = 0
    timed: int = 0
    watched: timedelta = timedelta()

    @property
    def item(self) -> Item:
        return next(iter(self.items.values()))

    @property
    def seconds(self) -> int | None:
        return None if self.plays and not self.timed and not self.watched else _seconds(self.watched)


@dataclass
class _Tally:
    """Totals within one year. Plays belong to the year they started in, watch time to the year
    it happened in, so a play from last New Year's Eve can add time without adding a play."""

    entries: list[tuple[Play, bool, timedelta]] = field(default_factory=list)
    """Each play, whether it started this year, and its watch time this year."""
    plays: int = 0
    timed: int = 0
    watched: timedelta = timedelta()
    people: set[str] = field(default_factory=set)
    plays_by_month: dict[int, int] = field(default_factory=lambda: defaultdict(int))
    by_month: dict[int, timedelta] = field(default_factory=lambda: defaultdict(timedelta))
    by_date: dict[date, timedelta] = field(default_factory=lambda: defaultdict(timedelta))
    by_weekday: dict[int, timedelta] = field(default_factory=lambda: defaultdict(timedelta))
    by_hour: dict[int, timedelta] = field(default_factory=lambda: defaultdict(timedelta))

    @classmethod
    def of(cls, plays: Iterable[Play], window: YearWindow) -> "_Tally":
        tally = cls()
        for play in plays:
            started = play.start.astimezone(window.zone)
            here, watched = started.year == window.year, timedelta()
            for local, length in split_by_hour(play, window.zone):
                if local.year == window.year:
                    watched += length
                    tally.by_month[local.month] += length
                    tally.by_date[local.date()] += length
                    tally.by_weekday[local.isoweekday()] += length
                    tally.by_hour[local.hour] += length
            if here or watched:
                tally.entries.append((play, here, watched))
                tally.watched += watched
                tally.people.add(play.user_id)
            if here:
                tally.plays += 1
                tally.timed += play.watched is not None
                tally.plays_by_month[started.month] += 1
        return tally

    @property
    def seconds(self) -> int | None:
        return None if self.plays and not self.timed and not self.watched else _seconds(self.watched)

    def grouped(self, key: Callable[[Item], str | None]) -> list[_Group]:
        groups: dict[str, _Group] = defaultdict(_Group)
        for play, here, watched in self.entries:
            name = key(play.item)
            if name is None:
                continue
            group = groups[name]
            group.items[play.item.key] = play.item
            group.plays += here
            group.timed += here and play.watched is not None
            group.watched += watched
        return list(groups.values())


def _period(history: PlaybackHistory, now: datetime) -> Period:
    window, zone = history.window, history.window.zone
    so_far = now < window.end
    last = (min(window.end, now) - timedelta(microseconds=1)).astimezone(zone).date()
    starts = history.source_start.astimezone(zone).date()
    return Period(first_day=min(last, max(date(window.year, 1, 1), starts)), last_day=last,
                  log_starts=starts, complete=history.covers_year_start and not so_far, so_far=so_far)


def _months(tally: _Tally, window: YearWindow, since: datetime, until: datetime) -> list[Month]:
    out = []
    for m in range(1, 13):
        start = datetime(window.year, m, 1, tzinfo=window.zone).astimezone(UTC)
        end = window.end if m == 12 else datetime(
            window.year, m + 1, 1, tzinfo=window.zone).astimezone(UTC)
        coverage = ("none" if until <= start or since >= end else
                    "full" if since <= start and end <= until else "partial")
        out.append(Month(month=m, plays=tally.plays_by_month[m], coverage=coverage,
                         watch_seconds=_seconds(tally.by_month[m])))
    return out


def _top_movies(groups: list[_Group]) -> list[Movie]:
    ranked = sorted((g for g in groups if g.plays),
                    key=lambda g: (-g.plays, -g.watched, g.item.title, g.item.key))
    return [Movie(item_id=g.item.library_id, title=g.item.title, year=g.item.year, plays=g.plays,
                  watch_seconds=g.seconds, in_library=g.item.library_id is not None)
            for g in ranked[:TOP]]


def _top_shows(groups: list[_Group]) -> list[TopShow]:
    ranked = sorted(groups, key=lambda g: (
        -g.watched, -g.plays, g.item.show.title, g.item.show.key))
    return [TopShow(series_id=g.item.show.library_id, title=g.item.show.title, episodes=len(g.items),
                    plays=g.plays, watch_seconds=g.seconds,
                    in_library=g.item.show.library_id is not None)
            for g in ranked[:TOP]]


def _top_episodes(groups: list[_Group]) -> list[Episode]:
    def show(item: Item) -> str:
        return item.show.title if item.show else ""

    ranked = sorted((g for g in groups if g.plays), key=lambda g: (
        -g.plays, -g.watched, g.item.title or "", show(g.item), g.item.key))
    return [Episode(item_id=g.item.library_id, title=g.item.title or "", show=show(g.item) or None,
                    series_id=g.item.show.library_id if g.item.show else None,
                    season=g.item.season, number=g.item.number, plays=g.plays,
                    watch_seconds=g.seconds, in_library=g.item.library_id is not None)
            for g in ranked[:TOP]]


def _genres(tally: _Tally) -> tuple[Fraction, list[Genre]]:
    """(share of watch time that has genres, every genre's share of that time)."""
    # Fractions keep thirds exact, so the order of plays can't change the result.
    micros: dict[str, Fraction] = defaultdict(Fraction)
    for play, _, watched in tally.entries:
        for genre in play.item.genres:
            micros[genre] += Fraction(watched // timedelta(microseconds=1), len(play.item.genres))
    known = sum(micros.values(), Fraction())
    if not known:
        return Fraction(), []
    ranked = sorted(((n, t) for n, t in micros.items() if t), key=lambda x: (-x[1], x[0]))
    return known / (tally.watched // timedelta(microseconds=1)), [
        Genre(name=n, share=round(float(t / known), 4), watch_seconds=round(t / 1_000_000))
        for n, t in ranked]


def _last_year(previous: PlaybackHistory | None, library: Library, user: str, now: datetime,
               period: Period) -> timedelta | None:
    """Last year's watch time, or None unless the log covers both years in full."""
    if not previous or not previous.covers_year_start or not period.complete:
        return None
    plays = find_plays(previous.events, library, now)
    return _Tally.of((p for p in plays if p.user_id == user), previous.window).watched


def _comparisons(watched: timedelta, last_year: timedelta | None) -> list[Comparison]:
    """Up to three. When there are four to choose from, the space station gives way."""
    out = []
    if last_year:
        out.append(Comparison(kind="last_year", value=round(watched / last_year - 1, 4)))
    out.append(Comparison(kind="days_non_stop", value=round(watched / timedelta(days=1), 2)))
    if watched >= LEAST_FOR_MOON:
        out.append(Comparison(kind="moon_trips", value=round(watched / MOON_TRIP, 2)))
    out.append(Comparison(kind="space_station_laps", value=round(watched / SPACE_STATION_LAP, 2)))
    return out[:3]


def _busiest(times: dict, order: Iterable) -> int | date | None:
    """The key with the most time, or the earliest of them if tied."""
    return max(order, key=lambda k: times[k], default=None)


def _share(part: timedelta, whole: timedelta) -> float:
    return round(part / whole, 4)


def _seconds(length: timedelta) -> int:
    return round(length / timedelta(seconds=1))
