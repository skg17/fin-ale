import asyncio
from datetime import timedelta

import pytest
from logs import Log
from pydantic import SecretStr

from conftest import KEY, MINUTE
from fin_ale import errors
from fin_ale.config import Connection
from fin_ale.jellyfin import JellyfinClient
from fin_ale.library_source import AT_ONCE, LibrarySource


def use(fake, action, **sizes):
    async def run():
        async with JellyfinClient(Connection(fake.url, SecretStr(KEY))) as client:
            return await action(LibrarySource(client, **sizes))
    return asyncio.run(run())


def add(fake, id, type="Movie", **fields):
    fake.library[id] = {"Id": id, "Type": type, "Name": id, **fields}


def test_people_are_sorted_and_ids_are_plain(jellyfin):
    jellyfin.users = [{"Id": "AB-cd", "Name": "zoe"}, {"Id": "02", "Name": "Ann"}]
    assert [(u.id, u.name) for u in use(jellyfin, lambda s: s.users())] == [
        ("02", "Ann"), ("abcd", "zoe")]


def test_details_reach_the_library(jellyfin):
    add(jellyfin, "e1", "Episode", SeriesId="s1", SeriesName="Show", RunTimeTicks=40 * MINUTE,
        ParentIndexNumber=2, IndexNumber=3)
    add(jellyfin, "s1", "Series", Name="Show", Genres=["Drama"])
    events = Log().start(0, "e1").events
    lookup = use(jellyfin, lambda s: s.fetch(events))
    item = lookup.library.identify(events)[1]
    assert (item.show.title, item.genres, item.season, item.number, item.runtime) == (
        "Show", ("Drama",), 2, 3, timedelta(minutes=40))


def test_batches_pages_and_progress(jellyfin):
    log = Log()
    for n in range(25):
        log.start(n, f"m{n:02}")
        if n >= 5:
            add(jellyfin, f"m{n:02}")
    seen = []
    lookup = use(jellyfin, lambda s: s.fetch(log.events, lambda *p: seen.append(p)),
                 batch_size=4, page_size=6)
    assert (lookup.asked, lookup.found) == (25, 20)
    assert seen[0] == (0, 25) and seen[-1] == (25, 25) and len(seen) == 8
    listing = [q for _, path, q, _ in jellyfin.requests if path == "/Items" and "ids" not in q]
    assert [q["startIndex"] for q in listing] == ["0", "6", "12", "18"]


def test_unknown_ids_do_not_bring_in_folders(jellyfin):
    """Jellyfin answers with its top folders when it recognises none of the ids."""
    lookup = use(jellyfin, lambda s: s.fetch(Log().start(0, "gone").events))
    assert lookup.found == 0
    assert not lookup.library._items  # pylint: disable=protected-access


def test_nothing_played(jellyfin):
    assert use(jellyfin, lambda s: s.fetch([])).asked == 0


@pytest.mark.parametrize("answer, error", [
    ((200, {}, b'{"Items": [{"Id": "x", "Genres": "secret title"}]}'), errors.InvalidResponse),
    ((500, {}, b""), errors.ServerFailure), ((401, {}, b""), errors.InvalidApiKey)])
def test_failures_are_plain_errors(jellyfin, answer, error):
    jellyfin.override["/Items"] = answer
    log = Log()
    for n in range(AT_ONCE * 2):
        log.start(n, f"m{n}")
    with pytest.raises(error) as caught:
        use(jellyfin, lambda s: s.fetch(log.events), batch_size=1)
    assert "secret title" not in str(caught.value)
    assert caught.value.__context__ is None
