import asyncio

import httpx
import pytest

from conftest import KEY, MINUTE
from fin_ale.app import create_app
from fin_ale.cli import main


@pytest.fixture(autouse=True)
def environment(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    for name in ("FIN_ALE_URL", "FIN_ALE_TIMEZONE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("FIN_ALE_API_KEY", KEY)


def test_check(jellyfin, capsys):
    assert main(["check", "--url", jellyfin.url]) == 0
    out = capsys.readouterr().out
    assert "Test Server, running Jellyfin 12.4.0" in out
    assert "starts on 2024-08-02" in out


def test_fetch_prints_counts_and_saves_nothing(jellyfin, capsys, tmp_path):
    assert main(["fetch", "--url", jellyfin.url, "--year", "2024", "--timezone", "UTC"]) == 0
    out, err = capsys.readouterr()
    assert "Starts logged   12" in out and "Stops logged    18" in out
    assert "Partly covered" in out
    assert "Item 1" not in out and KEY not in out + err
    assert list(tmp_path.iterdir()) == []


def test_failures_are_one_line(jellyfin, capsys, monkeypatch):
    monkeypatch.setenv("FIN_ALE_API_KEY", "wrong")
    assert main(["check", "--url", jellyfin.url]) == 1
    assert capsys.readouterr().err == "Error: Jellyfin didn't accept this API key.\n"


def test_future_year(jellyfin, capsys):
    assert main(["fetch", "--url", jellyfin.url, "--year", "2999", "--timezone", "UTC"]) == 1
    assert "hasn't started yet" in capsys.readouterr().err
    assert jellyfin.requests == []


def test_no_terminal_to_ask_for_the_key(capsys, monkeypatch):
    monkeypatch.delenv("FIN_ALE_API_KEY")
    monkeypatch.setattr("sys.stdin.isatty", lambda: False, raising=False)
    assert main(["check", "--url", "http://host"]) == 1
    assert "FIN_ALE_API_KEY" in capsys.readouterr().err


def test_web_app_starts():
    async def get(path):
        transport = httpx.ASGITransport(create_app())
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.get(path)

    assert asyncio.run(get("/health")).json()["status"] == "ok"
    assert asyncio.run(get("/docs")).status_code == 404


def test_recap(jellyfin, capsys, tmp_path):
    for e in jellyfin.entries:
        jellyfin.library[e["ItemId"]] = {
            "Id": e["ItemId"], "Type": "Movie", "Name": "Film " + e["ItemId"][:4],
            "RunTimeTicks": 90 * MINUTE, "Genres": ["Drama"]}
    command = ["recap", "--url", jellyfin.url, "--year", "2026", "--timezone", "UTC", "--user"]
    assert main([*command, "user 1"]) == 0
    out = capsys.readouterr().out
    assert "User 1 in 2026" in out and "1. Film " in out and "Drama 100%" in out
    assert "cover 100% of watch time" in out
    shareable = out[out.index("How complete it is"):]
    assert "Film" not in shareable and "User 1" not in shareable
    assert list(tmp_path.iterdir()) == []
    assert main([*command, "nobody"]) == 1
    assert "no one by that name" in capsys.readouterr().err
