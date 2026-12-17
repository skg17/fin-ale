import json
import random
import re
from dataclasses import replace
from pathlib import Path

import pytest
from logs import LATER, Log, at, episode, library, movie, sample_events, series

from fin_ale import errors, recap
from fin_ale.history import PlaybackHistory, YearWindow, load_zone
from fin_ale.recap import build_recap

SAMPLE_USER = "db08aac4-0ca6-4be0-cca9-ea0b894e6fed"  # dashes on purpose
ANY = library(*(movie(f"m{n}") for n in range(9)))


def build(log, lib=ANY, user="ann", now=LATER, previous=None, **options):
    return build_recap(log.history(**options), lib, user, now=now, previous=previous)


def five_plays(log=None, minutes=60, item=lambda n: f"m{n}"):
    log = log or Log()
    for n in range(5):
        log.play(n * 1440, minutes, item(n))
    return log


def sample(year=2026, zone="UTC", user=SAMPLE_USER):
    window = YearWindow(year, load_zone(zone))
    events = [e for e in sample_events() if window.read_start <= e.at < window.read_end]
    history = PlaybackHistory(window, tuple(events), sample_events()[0].at)
    return build_recap(history, library(), user, now=LATER, user_name="User 1")


# The saved sample

@pytest.mark.parametrize("zone, day, weekday, hour", [
    ("UTC", "2026-04-14", 2, 0), ("America/New_York", "2026-04-13", 1, 20),
    ("Australia/Sydney", "2026-04-14", 2, 10)])
def test_sample_year(zone, day, weekday, hour):
    result = sample(zone=zone)
    assert (result.busiest_month.month, str(result.busiest_date.date)) == (4, day)
    assert (result.busiest_weekday.weekday, result.busiest_hour.hour) == (weekday, hour)
    assert (result.person.id, result.person.name) == (SAMPLE_USER.replace("-", ""), "User 1")


def test_sample_household_adds_up():
    years = [sample(2024), sample(2026)]
    assert sum(r.plays for r in years) == 18
    assert sum(r.household.plays for r in years) == 21
    assert sum(r.household.plays_with_time for r in years) == 19
    assert round(sum(r.household.watch_seconds for r in years) / 3600, 1) == 7.7
    assert years[1].household.people == 2
    assert years[1].household.person_share == round(
        years[1].watch_seconds / years[1].household.watch_seconds, 4)
    assert not years[0].period.complete and "log_starts_late" in years[0].flags["plays"].notes


# Year and time zone edges

def test_new_years_eve_splits_time_but_counts_once():
    log = five_plays(Log("2026-02-01T12:00")).play("2025-12-31T23:30", 90, "m7")
    old, new = build(log, year=2025), build(log)
    assert (old.plays, old.watch_seconds, new.plays, new.watch_seconds) == (1, 1800, 5, 5 * 3600 + 3600)
    assert new.months[0].model_dump() == {
        "month": 1, "plays": 0, "watch_seconds": 3600, "coverage": "full"}
    assert "m7" not in [m.title for m in new.top_movies]


def test_year_depends_on_the_time_zone():
    log = Log("2026-01-01T03:00").play(0, 60, "m1")  # 10 PM on 31 December in New York
    assert build(log).plays == 1
    assert build(log, zone="America/New_York").plays == 0
    assert build(log, zone="America/New_York", year=2025).plays == 1


def test_only_the_chosen_person_is_counted():
    log = five_plays().play(9000, 60, "m6", user="bob")
    result = build(log)
    assert (result.plays, result.household.plays, result.household.people) == (5, 6, 2)
    assert "m6" not in result.model_dump_json()


def test_leap_day_and_the_last_second_of_the_year():
    log = five_plays(Log("2028-02-01T12:00")).play("2028-02-29T20:00", 90, "m6")
    log.play("2028-12-31T23:59:59", 60, "m7")
    result = build(log, year=2028)
    assert str(result.busiest_date.date) == "2028-02-29"
    assert (result.plays, result.months[11].plays, result.months[11].watch_seconds) == (7, 1, 1)


def test_months_follow_the_clock_changes():
    """New York's March is an hour short, but its history still covers all of it."""
    result = build(five_plays(), zone="America/New_York", since="2026-03-01T05:00")
    assert [m.coverage for m in result.months][:4] == ["none", "none", "full", "full"]
    late = build(five_plays(), zone="America/New_York", since="2026-03-01T05:01")
    assert late.months[2].coverage == "partial"


# Coverage

def test_year_not_over():
    result = build(five_plays(), now=at("2026-05-20T09:00"), since="2026-03-10")
    assert result.period.model_dump(mode="json") == {
        "first_day": "2026-03-10", "last_day": "2026-05-20", "log_starts": "2026-03-10",
        "complete": False, "so_far": True}
    assert [m.coverage for m in result.months] == (
        ["none"] * 2 + ["partial", "full", "partial"] + ["none"] * 7)
    assert result.flags["busiest_month"].notes == [
        "log_starts_late", "year_not_over", "month_partly_covered"]


def test_year_in_the_future():
    with pytest.raises(errors.InvalidSettings):
        build(Log(), now=at("2025-06-01"))


# Rankings

def test_movies_rank_by_plays_then_time_then_title():
    log = Log()
    for n, (item, length) in enumerate([("a", 30), ("b", 50), ("b", 50), ("c", 40), ("d", 30)]):
        log.play(n * 1440, length, item)
    result = build(log, library(*(movie(i) for i in "abcd")))
    assert [(m.title, m.plays) for m in result.top_movies] == [("b", 2), ("c", 1), ("a", 1), ("d", 1)]
    assert result.flags["top_shows"].missing == result.flags["top_episodes"].missing == "none_watched"


def episodes_log(*plays):
    log = Log()
    for n, (item, title, length) in enumerate(plays):
        log.play(n * 1440, length, item, title=title)
    return log


def test_shows_rank_by_watch_time_and_include_deleted_episodes():
    log = episodes_log(("s1", "Short - One", 10), ("s2", "Short - Two", 10), ("s1", "Short - One", 10),
                       ("l1", "Long - One", 40), ("gone", "Long - Lost", 45))
    result = build(log, library(series("S", "Short"), series("L", "Long"),
                                episode("s1", "One", "S", "Short"), episode("s2", "Two", "S", "Short"),
                                episode("l1", "One", "L", "Long")))
    assert [(s.title, s.plays, s.episodes, s.watch_seconds) for s in result.top_shows] == [
        ("Long", 2, 2, 85 * 60), ("Short", 3, 2, 30 * 60)]
    assert [(e.title, e.show, e.plays) for e in result.top_episodes][0] == ("One", "Short", 2)
    lost = next(e for e in result.top_episodes if e.title == "Lost")
    assert (lost.in_library, lost.item_id, lost.series_id) == (False, None, "L")


def test_episodes_hidden_when_nothing_was_repeated():
    log = episodes_log(*((f"e{n}", f"Show - {n}", 20) for n in range(5)))
    result = build(log, library())
    assert (result.top_episodes, result.flags["top_episodes"].missing) == ([], "no_repeats")
    assert result.top_shows[0].in_library is False


def test_unknown_items_count_in_totals_only():
    log = five_plays().play(9000, 60, "x", title="Maybe - Something")
    result = build(log)
    assert (result.plays, result.unknown_plays, len(result.top_movies)) == (6, 1, 5)
    assert "unknown_items" in result.flags["top_movies"].notes
    assert "Maybe" not in result.model_dump_json()


def test_ties_go_to_the_earliest():
    result = build(five_plays(Log("2026-05-06T12:00")))  # a Wednesday; five equal days, Wed to Sun
    assert (str(result.busiest_date.date), result.busiest_weekday.weekday) == ("2026-05-06", 3)


# Genres

def test_genres_split_evenly():
    lib = library(movie("m0", genres=["A", "B", "C"]), movie("m1", genres=["B"]),
                  *(movie(f"m{n}") for n in (2, 3, 4)))
    result = build(five_plays(), lib)
    assert result.genre_coverage == 0.4
    assert [(g.name, g.share, g.watch_seconds) for g in result.top_genres] == [
        ("B", 0.6667, 4800), ("A", 0.1667, 1200), ("C", 0.1667, 1200)]
    assert "some_without_genres" in result.flags["top_genres"].notes


def test_genres_hidden_below_a_quarter():
    result = build(five_plays(), library(movie("m0", genres=["A"]), *(movie(f"m{n}") for n in range(1, 5))))
    assert (result.genre_coverage, result.top_genres) == (0.2, [])
    assert result.flags["top_genres"].missing == "few_genres"


# Comparisons

def test_comparisons():
    short = build(five_plays(minutes=11))
    assert (short.comparisons, short.flags["comparisons"].missing) == ([], "under_one_hour")
    result = build(five_plays(minutes=90))
    assert [(c.kind, c.value) for c in result.comparisons] == [
        ("days_non_stop", 0.31), ("space_station_laps", 5.0)]


def year_of(year, plays):
    log = Log(f"{year}-02-01T00:00")
    for n in range(plays):
        log.play(n * 1440, 100, f"m{n % 9}")
    return log


def test_last_year_needs_both_years_in_full():
    this, last = year_of(2026, 60), year_of(2025, 40)

    def kinds(result):
        return [c.kind for c in result.comparisons]

    both = build(this, previous=last.history(2025))
    assert kinds(both) == ["last_year", "days_non_stop", "moon_trips"]
    assert both.comparisons[0].value == 0.5
    without = ["days_non_stop", "moon_trips", "space_station_laps"]
    assert kinds(build(this)) == without
    assert kinds(build(this, previous=last.history(2025, since="2025-01-05"))) == without
    assert kinds(build(this, previous=last.history(2025), now=at("2026-12-20"))) == without
    with pytest.raises(ValueError):
        build(this, previous=last.history(2024))


# Missing data

def hidden(result):
    return {name for name, flag in result.flags.items() if flag.missing}


def test_under_five_plays_shows_totals_only():
    result = build(Log().play(0, 60, "m1").play(200, 60, "m2"))
    assert (result.plays, result.watch_seconds, result.household.plays) == (2, 7200, 2)
    assert hidden(result) == set(result.flags) - {"plays", "watch_seconds", "household"}
    assert result.flags["top_movies"].missing == "too_few_plays"


def test_nobody_watched():
    result = build(Log())
    assert (result.plays, result.watch_seconds, result.household.person_share) == (0, 0, None)
    assert result.flags["months"].missing == "no_plays"


def test_plays_without_any_watch_time():
    log = Log()
    for n in range(5):
        log.start(n * 1440, f"gone{n}")
    result = build(log, library())
    assert (result.plays, result.plays_with_time, result.watch_seconds) == (5, 0, None)
    assert result.flags["watch_seconds"].missing == "no_watch_time"
    assert result.flags["watch_seconds"].notes == ["plays_without_time"]
    assert len(result.top_movies) == 5 and result.top_movies[0].watch_seconds is None
    assert result.busiest_hour is None and result.hour_seconds == []


# The object itself

def test_same_input_gives_the_same_output():
    log = five_plays().play(9000, 47, "m1").play(9100, 13, "m8", user="bob")
    items = [movie(f"m{n}", genres=["A", "B", "C"][: n % 4]) for n in range(9)]
    history, expected = log.history(), None
    for seed in range(5):
        random.Random(seed).shuffle(items)
        again = build_recap(replace(history), library(*items), "ann", now=LATER).model_dump_json()
        expected = expected or again
        assert again == expected


def test_survives_json():
    result = sample()
    plain = json.loads(result.model_dump_json())
    assert plain["busiest_date"]["date"] == "2026-04-14"
    assert recap.Recap.model_validate(plain) == result


def test_every_flag_names_a_field():
    assert set(sample().flags) <= set(recap.Recap.model_fields)


def test_every_field_and_code_is_documented():
    page = Path(__file__).parents[1] / "docs" / "recap-data.md"
    documented = set(re.findall(r"`([a-z_]+)`", page.read_text()))
    models = [m for m in vars(recap).values() if isinstance(m, type) and issubclass(m, recap._Data)]  # pylint: disable=protected-access
    names = {f for m in models for f in m.model_fields}
    codes = {*recap.Missing.__args__, *recap.Note.__args__}
    assert names | codes <= documented
