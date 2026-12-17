"""Make web/example.json: an invented year, run through the real calculations.

    .venv/bin/python tools/make_example.py"""

import random
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fin_ale.history import EventKind, PlaybackEvent, PlaybackHistory, YearWindow, load_zone  # noqa: E402
from fin_ale.library import Library, LibraryItem  # noqa: E402
from fin_ale.recap import build_recap  # noqa: E402

SHOWS = [("Harbour Lights", 52, ("Drama", "Crime"), 60), ("The Night Desk", 24, ("Comedy",), 48),
         ("Small Orchard", 45, ("Drama",), 20), ("Cold Harbour Road", 50, ("Mystery",), 14),
         ("Nine Tiny Planets", 25, ("Science Fiction", "Comedy"), 22)]
FILMS = [("Paper Comets", 2019, 104, "Science Fiction", 4), ("The Long Ferry", 2022, 121, "Drama", 3),
         ("Winter Static", 1998, 97, "Thriller", 2), ("A Map of Small Hours", 2024, 110, "Romance", 2),
         ("Goose", 2016, 88, "Comedy", 1), ("The Understudy's Understudy", 2007, 93, "Comedy", 1)]
HOURS = [1, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 3, 3, 2, 2, 3, 5, 8, 15, 24, 18, 9, 3]
MONTHS = [7, 6, 5, 5, 4, 3, 3, 4, 6, 9, 13, 9]


def main() -> None:
    chance = random.Random(2)
    items, plays = [], []
    for s, (show, minutes, genres, count) in enumerate(SHOWS):
        items.append(LibraryItem(f"show{s}", "Series", show, genres=genres))
        for n in range(count):
            name = "The Storm" if (s, n) == (0, 7) else f"Part {n + 1}"
            items.append(LibraryItem(f"s{s}e{n}", "Episode", name, timedelta(minutes=minutes),
                                     series_id=f"show{s}", series_title=show, season=n // 10 + 1,
                                     number=n % 10 + 1))
            plays += [items[-1]] * (3 if name == "The Storm" else 1)
    for f, (title, year, minutes, genre, count) in enumerate(FILMS):
        items.append(LibraryItem(f"film{f}", "Movie", title, timedelta(minutes=minutes), (genre,), year))
        plays += [items[-1]] * count
    events = []

    def watch(user: str, item: LibraryItem) -> None:
        month = chance.choices(range(1, 13), MONTHS)[0]
        day = chance.choices(range(1, 29), [3 if datetime(2025, month, d).weekday() > 4 else 1
                                            for d in range(1, 29)])[0]
        start = datetime(2025, month, day, chance.choices(range(24), HOURS)[0],
                         chance.randrange(60), tzinfo=UTC)
        for kind, at, verb in ((EventKind.START, start, "is playing"),
                               (EventKind.STOP, start + item.runtime, "has finished playing")):
            events.append(PlaybackEvent(len(events), kind, at, user, item.id,
                                        f"{user} {verb} {item.logged_title} on TV{len(events) // 2}"))

    for item in plays:
        watch("sam", item)
    for _ in range(260):
        watch(chance.choice(["ann", "lee"]), chance.choice(items[1:40]))
    events.sort(key=lambda e: (e.at, e.id))
    history = PlaybackHistory(YearWindow(2025, load_zone("Europe/London")), tuple(events),
                              datetime(2024, 8, 2, tzinfo=UTC))
    recap = build_recap(history, Library(items), "sam", user_name="Sam",
                        now=datetime(2026, 1, 2, tzinfo=UTC))
    (ROOT / "web" / "example.json").write_text(recap.model_dump_json(indent=1) + "\n")
    print(f"{recap.plays} plays, {recap.watch_seconds / 3600:.0f} hours")


if __name__ == "__main__":
    main()
