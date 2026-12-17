"""Random logs, where every figure must agree with the others and with a second implementation.

The seeds are fixed, so a failure always happens again. Runs in Pyodide, like test_plays.py."""

import importlib.util
import random
from datetime import timedelta
from pathlib import Path

import pytest
from logs import LATER, Log, library

from fin_ale.history import EventKind
from fin_ale.library import LibraryItem
from fin_ale.plays import find_plays, find_sessions
from fin_ale.recap import build_recap

ZONES = ["UTC", "America/New_York", "Australia/Lord_Howe", "Asia/Kathmandu", "Pacific/Kiritimati"]
TICKS = 600_000_000
RAW = [
    {"Id": "a1", "Type": "Movie", "Name": "Comet", "RunTimeTicks": 100 * TICKS, "Genres": ["Drama", "War"]},
    {"Id": "a2", "Type": "Movie", "Name": "Ferry", "RunTimeTicks": None, "Genres": []},
    {"Id": "a3", "Type": "Episode", "Name": "One", "RunTimeTicks": 25 * TICKS, "SeriesId": "b1",
     "SeriesName": "Harbour", "Genres": []},
    {"Id": "a4", "Type": "Episode", "Name": "Two", "RunTimeTicks": 50 * TICKS, "SeriesId": "b1",
     "SeriesName": "Harbour", "Genres": []}]
SERIES = {"Id": "b1", "Type": "Series", "Name": "Harbour", "Genres": ["Comedy"]}
TITLES = {"a1": "Comet", "a2": "Ferry", "a3": "Harbour - One", "a4": "Harbour - Two",
          "c1": "Harbour - Lost", "c2": "Old Film", "c3": "Odd - Thing"}  # c: deleted
LIBRARY = library(*(LibraryItem.from_jellyfin(raw) for raw in [*RAW, SERIES]))


def random_log(seed):
    """Two days either side of New Year, with missing, late and repeated stops."""
    chance, log, when = random.Random(seed), Log("2025-12-30T00:00"), 0
    for _ in range(chance.randrange(5, 60)):
        when += chance.choice([1, 3, 10, 29, 31, 90, 600])
        item, who = chance.choice(list(TITLES)), chance.choice(["ann", "ann", "bob"])
        where = dict(item=item, user=who, device=chance.choice(["TV", "Phone"]), title=TITLES[item])
        log.start(when, **where)
        if chance.random() < 0.8:
            log.stop(when + chance.choice([1, 2, 24, 45, 100, 300]), **where)
    return log


@pytest.mark.parametrize("seed", range(60))
def test_figures_agree_with_each_other(seed):
    log, zone = random_log(seed), ZONES[seed % len(ZONES)]
    recaps = {(year, user): build_recap(log.history(year, zone), LIBRARY, user, now=LATER)
              for year in (2025, 2026) for user in ("ann", "bob")}
    for (year, _), r in recaps.items():
        assert r.plays_with_time <= r.plays and r.unknown_plays <= r.plays
        for parts in ([m.watch_seconds for m in r.months], r.weekday_seconds, r.hour_seconds):
            assert not parts or abs(sum(parts) - r.watch_seconds) <= len(parts)
        assert not r.months or sum(m.plays for m in r.months) == r.plays
        if r.top_genres:
            assert abs(sum(g.share for g in r.top_genres) - 1) < 0.001
        if r.busiest_date:
            assert r.busiest_date.date.year == year
    for year in (2025, 2026):
        both = [recaps[year, user] for user in ("ann", "bob")]
        home = both[0].household
        assert home.plays == sum(r.plays for r in both)
        assert abs((home.watch_seconds or 0) - sum(r.watch_seconds or 0 for r in both)) <= 2


@pytest.mark.parametrize("seed", range(60))
def test_figures_agree_with_the_prototype(seed):
    """tools/capture_fixtures.py checked the rules on a real history, with its own code."""
    tool = prototype()
    log = random_log(seed)
    raw = [{"Id": e.id, "Type": "VideoPlayback" + "Stopped" * (e.kind is EventKind.STOP),
            "Date": f"{e.at:%Y-%m-%dT%H:%M:%SZ}", "UserId": e.user_id, "ItemId": e.item_id,
            "Name": e.description} for e in sorted(log.events, key=lambda e: (e.at, e.id))]
    theirs = tool.metric_check(raw, {i["Id"]: i for i in RAW}, [SERIES, *RAW[:2]])
    plays = find_plays(log.events, LIBRARY, LATER)
    watched = [p.watched for p in plays if p.watched is not None]
    total = theirs["all_history"]
    assert len(find_sessions(log.events, LIBRARY, LATER)) == theirs["sessions"]
    assert (len(plays), len(watched)) == (total["plays"], total["plays_with_watch_time"])
    assert round(sum(watched, timedelta()) / timedelta(hours=1), 1) == total["hours"]


def prototype():
    path = Path(__file__).parents[1] / "tools" / "capture_fixtures.py"
    spec = importlib.util.spec_from_file_location("capture_fixtures", path)
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    return tool
