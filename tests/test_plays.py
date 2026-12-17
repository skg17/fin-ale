"""The counting rules in docs/metrics.md."""

from collections import Counter
from datetime import timedelta

import pytest
from logs import LATER, Log, at, episode, library, movie, sample_events, series

from fin_ale.history import load_zone
from fin_ale.library import Kind, LibraryItem
from fin_ale.plays import find_plays, find_sessions, split_by_hour


def minutes(log, *items, now=LATER):
    """Each play's watch time in minutes, or None where it can't be told."""
    return [p.watched and p.watched / timedelta(minutes=1)
            for p in find_plays(log.events, library(*items), now)]


# The saved sample. Expected figures are listed in docs/metrics.md.

def test_sample_matches_the_documented_totals():
    sessions = find_sessions(sample_events(), library(), LATER)
    plays = find_plays(sample_events(), library(), LATER)
    timed = [p.watched for p in plays if p.watched is not None]
    assert (len(sessions), len(plays), len(timed)) == (26, 21, 19)
    assert round(sum(timed, timedelta()) / timedelta(hours=1), 1) == 7.7
    assert sorted(Counter(p.item.title for p in plays).values()) == [1] * 19 + [2]
    assert Counter(p.item.title for p in plays)["Item 12"] == 2


@pytest.mark.parametrize("zone, day, weekday, hour", [
    ("UTC", "2026-04-14", 2, 0), ("America/New_York", "2026-04-13", 1, 20),
    ("Australia/Sydney", "2026-04-14", 2, 10)])
def test_sample_busiest_times_for_user_1(zone, day, weekday, hour):
    plays = [p for p in find_plays(sample_events(), library(), LATER) if p.user_id.startswith("db08")]
    assert len(plays) == 18
    months, days, weekdays, hours = Counter(), Counter(), Counter(), Counter()
    for play in plays:
        for local, length in split_by_hour(play, load_zone(zone)):
            months[f"{local:%Y-%m}"] += length.total_seconds()
            days[local.date().isoformat()] += length.total_seconds()
            weekdays[local.isoweekday()] += length.total_seconds()
            hours[local.hour] += length.total_seconds()
    assert round(sum(hours.values()) / 3600, 1) == 7.2
    assert [c.most_common(1)[0][0] for c in (months, days, weekdays, hours)] == [
        "2026-04", day, weekday, hour]


# Where a session ends

def test_repeated_stops_are_ignored():
    log = Log().start(0).stop(20).stop(21).stop(45)
    assert minutes(log, movie()) == [20]


def test_stop_without_a_start_is_not_a_play():
    assert minutes(Log().stop(5).stop(300, "other"), movie()) == []


def test_stop_must_match_user_item_and_device():
    log = Log().start(0).stop(10, user="bob").stop(11, item="other").stop(12, device="Phone").stop(30)
    assert minutes(log, movie()) == [30]


def test_next_start_on_the_device_ends_a_session_without_a_stop():
    assert minutes(Log().start(0).play(25, 30, "other"), movie(), movie("other")) == [25, 30]


def test_starts_elsewhere_do_not_end_a_session():
    log = Log().start(0).play(10, 30, "other", device="Phone").play(20, 30, "third", user="bob").stop(60)
    assert minutes(log, movie()) == [60, 30, 30]


def test_runtime_caps_a_late_or_missing_stop():
    assert minutes(Log().start(0).stop(500), movie()) == [100]
    assert minutes(Log().start(0), movie()) == [100]


@pytest.mark.parametrize("stop, expected", [(240, 240), (241, None)])
def test_unknown_runtime_trusts_a_stop_for_four_hours(stop, expected):
    assert minutes(Log().start(0).stop(stop)) == [expected]


def test_unmatched_start_with_unknown_runtime_counts_without_time():
    assert minutes(Log().start(0)) == [None]


def test_still_playing_counts_up_to_now():
    assert minutes(Log().start(0), movie(), now=at("2026-05-01T12:30")) == [30]


def test_a_clock_behind_the_server_changes_nothing():
    assert minutes(Log().play(0, 50), movie(), now=at("2020-01-01")) == [50]


# Merging

@pytest.mark.parametrize("gap, expected", [(30, [40]), (31, [20, 20])])
def test_restart_within_thirty_minutes_is_one_play(gap, expected):
    assert minutes(Log().play(0, 20).play(20 + gap, 20), movie()) == expected


def test_restart_on_another_device_merges_without_double_counting():
    log = Log().start(0).start(10, device="Phone").stop(15).stop(40, device="Phone")
    assert minutes(log, movie()) == [40]


def test_merged_play_is_capped_at_the_runtime():
    assert minutes(Log().play(0, 80).play(85, 80), movie()) == [100]


@pytest.mark.parametrize("first, expected", [(89, [100]), (90, [90, 50])])
def test_rewatch_after_finishing_is_a_new_play(first, expected):
    assert minutes(Log().play(0, first).play(first + 5, 50), movie()) == expected


def test_stop_after_the_runtime_counts_as_finished():
    assert minutes(Log().play(0, 110).play(115, 50), movie()) == [100, 50]


@pytest.mark.parametrize("gap, expected", [(30, 1), (31, 2)])
def test_with_only_a_restart_to_go_on_the_gap_is_from_the_last_start(gap, expected):
    assert len(minutes(Log().start(0).start(gap))) == expected


def test_different_people_never_merge():
    assert minutes(Log().play(0, 20).play(22, 20, user="bob"), movie()) == [20, 20]


@pytest.mark.parametrize("length, expected", [(1.9, []), (2, [2])])
def test_too_short(length, expected):
    assert minutes(Log().play(0, length), movie()) == expected


def test_short_pieces_are_merged_before_the_length_check():
    assert minutes(Log().play(0, 1.5).play(3, 1.5), movie()) == [3]


def test_event_order_and_repeats_do_not_matter():
    log = Log().play(0, 20).play(25, 20).play(60, 30, "other")
    again = Log()
    again.events = log.events[::-1] + log.events
    lib = library(movie(), movie("other"))
    assert find_plays(log.events, lib, LATER) == find_plays(again.events, lib, LATER)


# Clock changes

def hours(log, zone):
    play, = find_plays(log.events, library(movie(minutes=300)), LATER)
    return [(f"{t:%d %H:%M}", d / timedelta(minutes=1)) for t, d in split_by_hour(play, load_zone(zone))]


def test_autumn_hour_is_repeated():
    assert hours(Log("2026-11-01T05:30").play(0, 120), "America/New_York") == [
        ("01 01:30", 30), ("01 01:00", 60), ("01 02:00", 30)]


def test_spring_hour_is_skipped():
    assert hours(Log("2026-03-08T06:30").play(0, 60), "America/New_York") == [
        ("08 01:30", 30), ("08 03:00", 30)]


def test_half_hour_time_zone():
    assert hours(Log("2026-05-01T18:00").play(0, 60), "Asia/Kolkata") == [
        ("01 23:30", 30), ("02 00:00", 30)]


# Identifying items

def identify(log, *items):
    return list(library(*items).identify(log.events).values())


def test_reads_jellyfins_item():
    item = LibraryItem.from_jellyfin({
        "Id": "AB-CD", "Type": "Episode", "Name": "Pilot", "RunTimeTicks": 24_000_000_000,
        "SeriesId": "EF-01", "SeriesName": "Show", "Genres": ["Drama", "Drama", ""],
        "ParentIndexNumber": 1, "IndexNumber": 2, "ProductionYear": 2020})
    assert item == LibraryItem("abcd", "Episode", "Pilot", timedelta(minutes=40), ("Drama",), 2020,
                               "ef01", "Show", 1, 2)
    assert item.logged_title == "Show - Pilot"


@pytest.mark.parametrize("ticks", [None, 0, -5])
def test_no_runtime(ticks):
    assert LibraryItem.from_jellyfin({"Id": "a", "RunTimeTicks": ticks}).runtime is None


def test_episode_takes_its_shows_genres():
    item, = identify(Log().start(0, "e1", title="Show - One"),
                     series("s", "Show", ["Drama"]), episode("e1", "One", "s", "Show", genres=["Own"]))
    assert (item.kind, item.genres, item.show.title) == (Kind.EPISODE, ("Drama",), "Show")


def test_deleted_without_a_dash_is_a_movie():
    item, = identify(Log().start(0, "x", title="Old Film"))
    assert (item.kind, item.title, item.library_id, item.runtime) == (Kind.MOVIE, "Old Film", None, None)


def test_deleted_episode_of_a_show_still_in_the_library():
    item, = identify(Log().start(0, "x", title="A - B - Pilot"), series("s", "A - B", ["Drama"]))
    assert (item.kind, item.title, item.show.library_id, item.genres) == (
        Kind.EPISODE, "Pilot", "s", ("Drama",))


def test_deleted_episodes_of_a_deleted_show():
    one, two, alone = identify(Log().start(0, "x", title="Gone - One").start(50, "y", title="Gone - Two")
                               .start(99, "z", title="Alone - Maybe"))
    assert one.kind is two.kind is Kind.EPISODE and one.show == two.show
    assert alone.kind is Kind.UNKNOWN


def test_readded_item_joins_its_old_history():
    log = Log().play(0, 20, "old", title="Film").play(25, 20, "new", title="Film")
    assert minutes(log, movie("new", title="Film")) == [40]


def test_readded_title_must_be_unique():
    item, = identify(Log().start(0, "old", title="Film"), movie("a", title="Film"), movie("b", title="Film"))
    assert (item.key, item.library_id) == ("old", None)


def test_unreadable_language_matches_on_user_and_item():
    log = Log().start(0, sentence="Ann spielt Film auf TV").stop(30, sentence="Ann hat Film beendet")
    assert minutes(log, movie()) == [30]
    gone = identify(log)[0]
    assert (gone.kind, gone.title) == (Kind.UNKNOWN, None)


def test_missing_item_id_falls_back_to_the_title():
    assert minutes(Log().play(0, 30, None, title="Film"), movie("f", title="Film")) == [30]
    nameless = Log().start(0, None, sentence="?").start(5, None, sentence="?")
    assert minutes(nameless) == [None, None]


def test_a_show_known_only_through_its_episodes():
    """The show itself can be missing from the library list."""
    played, lost = identify(
        Log().start(0, "e1", title="Show - One").start(50, "gone", title="Show - Two"),
        episode("e1", "One", "s", "Show", genres=["Own"]))
    assert (played.show.key, played.genres) == ("s", ("Own",))
    assert (lost.kind, lost.show.library_id) == (Kind.EPISODE, "s")


def test_an_episode_without_its_shows_id():
    loose = LibraryItem("e1", "Episode", "One", series_title="Show")
    item, = identify(Log().start(0, "e1", title="Show - One"), series("s", "Show", ["Drama"]), loose)
    assert (item.show.key, item.genres) == ("s", ("Drama",))


def test_other_videos_are_neither_movies_nor_shows():
    item, = identify(Log().start(0, "v", title="Holiday"), LibraryItem("v", "Video", ""))
    assert (item.kind, item.title) == (Kind.OTHER, "Holiday")


def test_two_shows_with_the_same_name_are_not_mixed_up():
    item, = identify(Log().start(0, "x", title="Twin - Pilot"), series("a", "Twin", ["A"]),
                     series("b", "Twin", ["B"]))
    assert (item.show.key, item.genres) == ("title:Twin", ())
