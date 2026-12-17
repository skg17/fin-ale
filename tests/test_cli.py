import asyncio

import httpx
import pytest

from conftest import KEY, LOG
from fin_ale.app import create_app
from fin_ale.cli import main


@pytest.fixture(autouse=True)
def environment(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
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
    jellyfin.stock_library()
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


def test_everything_can_be_asked_for(jellyfin, capsys, monkeypatch):
    """The key is typed at a hidden prompt, and nothing else is."""
    monkeypatch.delenv("FIN_ALE_API_KEY")
    jellyfin.stock_library()
    asked, hidden = [], []
    answers = iter(["UTC", jellyfin.url, "USER 1"])
    monkeypatch.setattr("sys.stdin.isatty", lambda: True, raising=False)
    monkeypatch.setattr("builtins.input", lambda prompt: asked.append(prompt) or next(answers))
    monkeypatch.setattr("getpass.getpass", lambda prompt: hidden.append(prompt) or f" {KEY} ")
    assert main(["recap", "--year", "2026"]) == 0
    assert [p.split(" (")[0] for p in asked] == ["Time zone", "Jellyfin address", "Whose recap? "]
    assert len(hidden) == 1 and "key" in hidden[0]
    out, err = capsys.readouterr()
    assert "User 1 in 2026" in out and KEY not in out + err


def test_settings_from_the_environment(jellyfin, capsys, monkeypatch):
    monkeypatch.setenv("FIN_ALE_URL", jellyfin.url)
    monkeypatch.setenv("FIN_ALE_TIMEZONE", "America/New_York")
    assert main(["fetch", "--year", "2026"]) == 0
    assert "2026 (America/New_York)" in capsys.readouterr().out


def test_the_key_has_no_option(capsys):
    """An option would leave it in the shell's history."""
    for option in ("--key", "--api-key"):
        with pytest.raises(SystemExit):
            main(["check", "--url", "http://host", option, KEY])


@pytest.mark.parametrize("stop", [KeyboardInterrupt, EOFError])
def test_cancelling(capsys, monkeypatch, stop):
    def cancel(_):
        raise stop

    monkeypatch.delenv("FIN_ALE_API_KEY")
    monkeypatch.setattr("sys.stdin.isatty", lambda: True, raising=False)
    monkeypatch.setattr("getpass.getpass", cancel)
    assert main(["check", "--url", "http://host"]) == 130
    assert capsys.readouterr().err == "\nCancelled.\n"


def test_skipping_certificate_checks_warns(secure_jellyfin, capsys):
    assert main(["check", "--url", secure_jellyfin.url]) == 1
    assert "isn't trusted" in capsys.readouterr().err
    assert main(["check", "--url", secure_jellyfin.url, "--insecure"]) == 0
    assert "could be intercepted" in capsys.readouterr().err


def test_a_server_cannot_rewrite_the_terminal(jellyfin, capsys):
    jellyfin.info["ServerName"] = "Nice\x1b[2J\r\x07Server"
    jellyfin.stock_library()
    for item in jellyfin.library.values():
        item["Name"] = "Film\x1b]0;title\x07"
    assert main(["recap", "--url", jellyfin.url, "--year", "2026", "--timezone", "UTC",
                 "--user", "User 1"]) == 0
    out = capsys.readouterr().out
    assert "Nice[2JServer" in out and not set(out) & {"\x1b", "\r", "\x07"}


def test_nothing_recorded_yet(jellyfin, capsys):
    jellyfin.entries = []
    assert main(["check", "--url", jellyfin.url]) == 0
    assert "log is empty so far" in capsys.readouterr().out
    assert main(["fetch", "--url", jellyfin.url, "--year", "2026", "--timezone", "UTC"]) == 1
    assert "log is empty" in capsys.readouterr().err


def test_someone_who_watched_nothing(jellyfin, capsys):
    jellyfin.users.append({"Id": "e" * 32, "Name": "Newcomer"})
    assert main(["recap", "--url", jellyfin.url, "--year", "2026", "--timezone", "UTC",
                 "--user", "newcomer"]) == 0
    out = capsys.readouterr().out
    assert "Top shows" not in out and "top_movies (no_plays)" in out and "Genres          none" in out


def test_a_server_error_is_one_line_without_its_text(jellyfin, capsys):
    jellyfin.override[LOG] = (500, {}, b"private details")
    assert main(["check", "--url", jellyfin.url]) == 1
    assert capsys.readouterr().err == "Error: The server answered with an error (HTTP 500).\n"
