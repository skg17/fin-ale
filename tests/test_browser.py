import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from conftest import KEY, LOG
from fin_ale.browser import Session


class Page:
    """Stands in for the web page: its fetch, and the session it talks to."""

    def __init__(self):
        self.error, self.stages, self.session = None, [], Session(self.fetch)

    async def fetch(self, url, headers):
        if self.error:
            return SimpleNamespace(status=0, body=None, error=self.error)
        async with httpx.AsyncClient(trust_env=False) as http:
            answer = await http.get(url, headers=json.loads(headers))
        return SimpleNamespace(status=answer.status_code, body=answer.content, error=None)

    def call(self, name, **arguments):
        return json.loads(asyncio.run(self.session.call(
            name, json.dumps(arguments), lambda *p: self.stages.append(p))))


@pytest.fixture
def page(jellyfin):
    jellyfin.stock_library()
    return Page()


def test_a_whole_visit(jellyfin, page):
    found = page.call("connect", url=jellyfin.url, key=KEY)["ok"]
    assert found["server"] == "Test Server" and found["log_starts"].startswith("2024-08-02")
    assert KEY not in json.dumps(found)
    person = next(u for u in found["users"] if u["name"] == "User 1")
    assert person["id"] in page.call("load", year=2026, zone="UTC")["ok"]["active"]
    recap = page.call("recap", user=person["id"])["ok"]
    assert (recap["person"]["name"], recap["year"]) == ("User 1", 2026)
    assert recap["plays"] > 5 and recap["top_genres"][0]["name"] == "Drama"
    assert list(dict.fromkeys(stage for stage, *_ in page.stages)) == [
        "server", "key", "history", "library", "recap"]


@pytest.mark.parametrize("error, kind", [
    ("TypeError", "BrowserBlocked"), ("TimeoutError", "ServerTimeout"),
    ("TooMuchData", "TooMuchData")])
def test_browser_failures(jellyfin, page, error, kind):
    page.error = error
    assert page.call("connect", url=jellyfin.url, key=KEY)["error"]["kind"] == kind


def test_wrong_key_then_right_key(jellyfin, page):
    assert page.call("connect", url=jellyfin.url, key="wrong")["error"]["kind"] == "InvalidApiKey"
    assert page.call("load", year=2026, zone="UTC")["error"]["kind"] == "InvalidSettings"
    assert "ok" in page.call("connect", url=jellyfin.url, key=KEY)


def test_steps_out_of_order(page):
    assert page.call("recap", user="x")["error"]["message"] == "Choose a year first."


def watched(number, when):
    """A start and a stop an hour later, by one person."""
    day, item = when[:10], f"{number:032x}"
    return [{"Id": number * 2 + stop, "Type": "VideoPlayback" + "Stopped" * stop, "ItemId": item,
             "Date": f"{day}T{10 + stop}:00:00Z", "UserId": "a" * 32,
             "Name": f"Ann {'has finished playing' if stop else 'is playing'} Film {number} on TV"}
            for stop in (0, 1)]


@pytest.mark.parametrize("first_entry, compared", [("2021-12-01", True), ("2022-01-05", False)])
def test_last_year_is_compared_when_the_log_covers_it(jellyfin, page, first_entry, compared):
    days = [first_entry] + [f"2022-0{n}-01" for n in range(2, 7)] + [f"2023-0{n}-01" for n in range(2, 9)]
    jellyfin.entries = [e for n, day in enumerate(days, 1) for e in watched(n, day)]
    jellyfin.users = [{"Id": "a" * 32, "Name": "Ann"}]
    page.call("connect", url=jellyfin.url, key=KEY)
    assert page.call("load", year=2023, zone="UTC")["ok"]["active"] == ["a" * 32]
    facts = {c["kind"]: c["value"] for c in page.call("recap", user="a" * 32)["ok"]["comparisons"]}
    assert facts.get("last_year") == (0.4 if compared else None)  # 7 hours after 5


def test_a_failed_year_forgets_the_one_before(jellyfin, page):
    page.call("connect", url=jellyfin.url, key=KEY)
    assert "ok" in page.call("load", year=2026, zone="UTC")
    assert page.call("load", year=2025, zone="UTC")["error"]["kind"] == "EmptyHistory"
    assert page.call("recap", user="x")["error"]["message"] == "Choose a year first."


def test_a_new_connection_forgets_the_last_one(jellyfin, page):
    page.call("connect", url=jellyfin.url, key=KEY)
    page.call("load", year=2026, zone="UTC")
    page.call("connect", url=jellyfin.url, key="wrong")
    assert page.call("recap", user="x")["error"]["message"] == "Choose a year first."


def test_the_key_goes_only_in_the_header_and_never_comes_back(jellyfin, page, capfd, caplog):
    caplog.set_level(0)
    answers = [page.call("connect", url=jellyfin.url, key=KEY), page.call("load", year=2026, zone="UTC")]
    jellyfin.override[LOG] = (500, {}, KEY.encode())
    answers.append(page.call("load", year=2026, zone="UTC"))
    page.error = "TypeError"
    answers.append(page.call("connect", url=jellyfin.url, key=KEY))
    out, err = capfd.readouterr()
    printed = [r.getMessage() for r in caplog.records if r.name.startswith("fin_ale")]
    assert KEY not in json.dumps(answers) + out + err and not printed
    assert {auth for *_, auth in jellyfin.requests} == {None, f'MediaBrowser Token="{KEY}"'}
    assert all(KEY not in str([path, query]) for _, path, query, _ in jellyfin.requests)


def test_unknown_action(page):
    assert page.call("delete_everything")["error"]["kind"] == "Unexpected"


def test_unexpected_errors_hide_their_text(page, monkeypatch):
    def broken(*_):
        raise RuntimeError("secret title")
    monkeypatch.setattr("fin_ale.browser.Connection", broken)
    error = page.call("connect", url="http://host", key=KEY)["error"]
    assert error["kind"] == "Unexpected" and "secret" not in error["message"]


def test_the_site_needs_no_command_line_packages():
    """httpx, FastAPI and ssl aren't shipped to the browser."""
    import subprocess
    import sys
    code = ("import sys; sys.modules.update(dict.fromkeys(['httpx', 'fastapi', 'ssl']));"
            "import fin_ale.browser")
    subprocess.run([sys.executable, "-c", code], check=True,
                   env={"PYTHONPATH": str(Path(__file__).parents[1] / "src")})
