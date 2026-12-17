import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest

from conftest import KEY, MINUTE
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
    for e in jellyfin.entries:
        jellyfin.library[e["ItemId"]] = {"Id": e["ItemId"], "Type": "Movie", "Name": "Film",
                                         "RunTimeTicks": 90 * MINUTE, "Genres": ["Drama"]}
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
    subprocess.run([sys.executable, "-c", code], check=True, env={"PYTHONPATH": "src"})
