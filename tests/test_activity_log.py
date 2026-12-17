import asyncio
import json
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import SecretStr

from conftest import KEY, LOG
from fin_ale import errors
from fin_ale.activity_log import ActivityLogSource
from fin_ale.config import Connection
from fin_ale.history import EventKind, YearWindow, load_zone
from fin_ale.jellyfin import JellyfinClient


def fetch(fake, year, zone="UTC", page_size=7):
    async def run():
        async with JellyfinClient(Connection(fake.url, SecretStr(KEY))) as client:
            return await ActivityLogSource(client, page_size).fetch(YearWindow(year, load_zone(zone)))
    return asyncio.run(run())


def entry(number, date, kind="VideoPlayback"):
    return {"Id": number, "Type": kind, "Date": date, "UserId": "AB-cd", "ItemId": None, "Name": "x"}


@pytest.mark.parametrize("legacy", [False, True])
@pytest.mark.parametrize("year, starts, stops", [(2024, 12, 18), (2026, 14, 16)])
def test_reads_a_year_across_pages(jellyfin, legacy, year, starts, stops):
    jellyfin.legacy = legacy
    jellyfin.entries += [entry(90001, "2026-04-20T00:00:00Z", "AudioPlayback"),
                         entry(90002, "2026-04-20T00:00:00Z", "SessionStarted")]
    history = fetch(jellyfin, year)
    kinds = [e.kind for e in history.in_year]
    assert (kinds.count(EventKind.START), kinds.count(EventKind.STOP)) == (starts, stops)
    assert list(history.events) == sorted(history.events, key=lambda e: e.at)
    assert history.covers_year_start == (year == 2026)


def test_first_event_matches_the_fixture(jellyfin):
    first = fetch(jellyfin, 2024).events[0]
    assert first.id == 18
    assert first.at == datetime(2024, 8, 2, 1, 39, 52, 922431, UTC)
    assert first.user_id == "db08aac40ca64be0cca9ea0b894e6fed"
    assert first.item_id == "af30fef1005464812027d688195166b3"
    assert first.description == "User 1 is playing Item 1 on Device 1"


def test_year_uses_the_chosen_time_zone_and_a_day_either_side(jellyfin):
    jellyfin.entries = [
        entry(1, "2025-12-31T04:59:59Z"),  # over a day before New York's new year
        entry(2, "2026-01-01T04:59:59Z"),  # still 2025 there
        entry(3, "2026-01-01T05:00:00Z"),
        entry(4, "2027-01-01T04:59:59.9999999Z"),
        entry(5, "2027-01-01T05:00:00Z"),  # already 2027 there
        entry(6, "2027-01-02T05:00:00Z")]
    history = fetch(jellyfin, 2026, "America/New_York")
    assert [e.id for e in history.events] == [2, 3, 4, 5]
    assert [e.id for e in history.in_year] == [3, 4]


def test_missing_item_id_is_kept(jellyfin):
    jellyfin.entries = [entry(1, "2026-05-01T00:00:00")]
    event = fetch(jellyfin, 2026).events[0]
    assert (event.item_id, event.user_id, event.at.tzinfo) == (None, "abcd", UTC)


def test_empty_log(jellyfin):
    jellyfin.entries = []
    with pytest.raises(errors.EmptyHistory, match="log is empty"):
        fetch(jellyfin, 2026)


def test_empty_year_says_when_history_starts(jellyfin):
    with pytest.raises(errors.EmptyHistory, match="No video playback found in 2025.*2024-08-02"):
        fetch(jellyfin, 2025)


@pytest.mark.parametrize("body", [
    b"<html>", b"[]", b'{"Items": null, "TotalRecordCount": 1}',
    b'{"Items": [], "TotalRecordCount": -1}'])
def test_malformed_page(jellyfin, body):
    jellyfin.override[LOG] = (200, {}, body)
    with pytest.raises(errors.InvalidResponse):
        fetch(jellyfin, 2026)


def test_malformed_entry_names_the_field_but_not_the_value(jellyfin):
    bad = {**entry(1, "2026-05-01T00:00:00Z"), "Name": ["Secret Film"]}
    jellyfin.entries = [bad]
    with pytest.raises(errors.InvalidResponse, match="Name field") as caught:
        fetch(jellyfin, 2026)
    assert "Secret Film" not in str(caught.value)
    assert caught.value.__context__ is None


def test_incomplete_log_is_an_error(jellyfin):
    page = {"Items": [entry(1, "2026-05-01T00:00:00Z")], "TotalRecordCount": 3}
    jellyfin.override[LOG] = (200, {}, json.dumps(page).encode())
    with pytest.raises(errors.InvalidResponse, match="only part"):
        fetch(jellyfin, 2026)


def test_an_empty_id_is_no_id(jellyfin):
    zeros = "00000000-0000-0000-0000-000000000000"
    jellyfin.entries = [{**entry(1, "2026-05-01T02:00:00+02:00"), "ItemId": zeros}]
    event = fetch(jellyfin, 2026).events[0]
    assert (event.item_id, event.at) == (None, datetime(2026, 5, 1, tzinfo=UTC))


def test_entries_added_while_reading_are_counted_once(jellyfin, monkeypatch):
    """Before 12.0 the newest come first, so a new entry pushes one onto the next page again."""
    jellyfin.legacy = True
    jellyfin.entries = [entry(n, f"2026-05-01T00:{n:02}:00Z") for n in range(1, 21)]
    real, pages = jellyfin.log_page, []

    def busy(query):
        pages.append(query)
        if len(pages) == 4:  # two to find the log's start, then one page of entries
            jellyfin.entries.append(entry(21, "2026-05-02T00:00:00Z"))
        return real(query)

    monkeypatch.setattr(jellyfin, "log_page", busy)
    assert [e.id for e in fetch(jellyfin, 2026).events] == list(range(1, 21))


@pytest.mark.parametrize("zone, start, hours", [
    ("UTC", "2028-01-01T00:00", 366 * 24), ("Pacific/Kiritimati", "2027-12-31T10:00", 366 * 24),
    ("Pacific/Pago_Pago", "2028-01-01T11:00", 366 * 24), ("Asia/Kolkata", "2027-12-31T18:30", 366 * 24),
    ("Australia/Sydney", "2027-12-31T13:00", 366 * 24), ("America/New_York", "2028-01-01T05:00", 366 * 24)])
def test_where_a_year_begins_and_ends(zone, start, hours):
    window = YearWindow(2028, load_zone(zone))
    assert window.start == datetime.fromisoformat(start).replace(tzinfo=UTC)
    assert window.end - window.start == timedelta(hours=hours)
    assert YearWindow(2029, window.zone).start == window.end
    assert (window.start - window.read_start, window.read_end - window.end) == (timedelta(days=1),) * 2


def test_bad_year_and_zone():
    with pytest.raises(errors.InvalidSettings):
        YearWindow(26, load_zone("UTC"))
    for name in ("Nowhere/Land", "../etc/passwd", ""):
        with pytest.raises(errors.InvalidSettings):
            load_zone(name)
