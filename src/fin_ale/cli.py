"""The fin-ale command: connect to Jellyfin, read a year of activity, and print a recap."""

import argparse
import asyncio
import getpass
import os
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from pydantic import SecretStr

from .activity_log import ActivityLogSource
from .config import Connection
from .errors import FinAleError, InvalidSettings
from .history import EventKind, PlaybackHistory, YearWindow, load_zone
from .jellyfin import JellyfinClient
from .library_source import LibraryLookup, LibrarySource, User
from .recap import Recap, build_recap


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return asyncio.run(_run(args, _window(args), _connection(args)))
    except FinAleError as err:
        print(f"Error: {err}", file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nCancelled.", file=sys.stderr)
        return 130


def _parser() -> argparse.ArgumentParser:
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--url", default=os.environ.get("FIN_ALE_URL"),
                        help="server address, such as http://jellyfin.local:8096")
    tls = shared.add_mutually_exclusive_group()
    tls.add_argument("--ca-file", type=Path, help="trust this certificate authority (PEM file)")
    tls.add_argument("--insecure", action="store_true", help="skip certificate checks")
    shared.add_argument("--timeout", type=float, default=30, help="seconds to wait (default 30)")

    parser = argparse.ArgumentParser(
        prog="fin-ale", description="Read a year of playback history from Jellyfin.",
        epilog="The admin API key is asked for at a hidden prompt, or read from FIN_ALE_API_KEY.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", parents=[shared], help="test the connection")
    fetch = commands.add_parser("fetch", parents=[shared], help="read one year of activity")
    recap = commands.add_parser("recap", parents=[shared], help="print one person's year")
    recap.add_argument("--user", help="whose recap, by name (asked for if left out)")
    for command in (fetch, recap):
        command.add_argument("--year", type=int, required=True)
        command.add_argument("--timezone", default=os.environ.get("FIN_ALE_TIMEZONE"),
                             help="such as America/New_York")
    return parser


def _window(args: argparse.Namespace) -> YearWindow | None:
    if args.command == "check":
        return None
    zone = load_zone(args.timezone or _ask("Time zone (such as America/New_York): ", "--timezone"))
    window = YearWindow(args.year, zone)
    if window.start > datetime.now(UTC):
        raise InvalidSettings(f"{args.year} hasn't started yet.")
    return window


def _connection(args: argparse.Namespace) -> Connection:
    url = args.url or _ask("Jellyfin address (such as http://jellyfin.local:8096): ", "--url")
    key = os.environ.get("FIN_ALE_API_KEY") or _ask(
        "Admin API key (hidden): ", "FIN_ALE_API_KEY", hidden=True)
    return Connection(url, SecretStr(key.strip()), verify_tls=not args.insecure,
                      ca_file=args.ca_file, timeout=args.timeout)


def _ask(prompt: str, setting: str, hidden: bool = False) -> str:
    if not sys.stdin.isatty():
        raise InvalidSettings(f"Set {setting} when running without a terminal.")
    return (getpass.getpass if hidden else input)(prompt).strip()


async def _run(args: argparse.Namespace, window: YearWindow | None, connection: Connection) -> int:
    if args.insecure:
        print("Warning: certificate checks are off, so the key could be intercepted.",
              file=sys.stderr)
    async with JellyfinClient(connection) as client:
        info = await client.check_server()
        print(f"Found {_printable(info.ServerName) or 'a server'}, "
              f"running Jellyfin {_printable(info.Version)}.")
        source = ActivityLogSource(client)
        if window is None:
            oldest = await source.check_access()
            print("The key works. " + (f"The activity log starts on {oldest:%Y-%m-%d} (UTC)."
                                       if oldest else "The activity log is empty so far."))
            return 0
        print(f"Reading {window.year}...")
        history = await source.fetch(window)
        if args.command == "fetch":
            _report(history)
            return 0
        library = LibrarySource(client)
        user = _choose(await library.users(), args.user)
        print("Looking up what was played in your library...")
        lookup = await library.fetch(history.events)
    _print_recap(build_recap(history, lookup.library, user.id, now=datetime.now(UTC),
                             user_name=user.name), lookup)
    return 0


def _choose(users: list[User], name: str | None) -> User:
    if not name:
        print("People: " + ", ".join(_printable(u.name) for u in users))
        name = _ask("Whose recap? ", "--user")
    # Jellyfin's user names ignore case, so at most one can match.
    for user in users:
        if user.name.casefold() == name.casefold():
            return user
    raise InvalidSettings("There is no one by that name on this server.")


def _print_recap(recap: Recap, lookup: LibraryLookup) -> None:
    def line(label: str, text: str) -> None:
        print(f"  {label:<16}{_printable(text)}")

    def ranked(label: str, rows: list[str]) -> None:
        for n, row in enumerate(rows):
            line("" if n else label, f"{n + 1}. {row}")

    print(f"\n{_printable(recap.person.name or 'Someone')} in {recap.year}"
          f"{' so far' if recap.period.so_far else ''}")
    line("Watch time", _hours(recap.watch_seconds))
    line("Plays", f"{recap.plays:,}")
    ranked("Top shows", [f"{s.title} ({_hours(s.watch_seconds)})" for s in recap.top_shows])
    ranked("Top movies", [f"{m.title} ({m.plays} plays)" for m in recap.top_movies])
    ranked("Top episodes", [f"{e.show or '?'}: {e.title} ({e.plays} plays)"
                            for e in recap.top_episodes])
    ranked("Top genres", [f"{g.name} {g.share:.0%}" for g in recap.top_genres[:5]])
    if recap.busiest_date:
        line("Biggest day", f"{recap.busiest_date.date} ({_hours(recap.busiest_date.watch_seconds)})")
    if recap.busiest_hour:
        line("Busiest hour", f"{recap.busiest_hour.hour}:00")

    print("\nHow complete it is (no titles or names, so safe to share)")
    line("Library items", f"{lookup.found:,} of {lookup.asked:,} played items found")
    line("Plays", f"{recap.plays:,}, {recap.plays_with_time:,} with watch time, "
                  f"{recap.unknown_plays:,} unidentified")
    line("Genres", "none" if recap.genre_coverage is None else
         f"cover {recap.genre_coverage:.0%} of watch time")
    hidden = [f"{name} ({flag.missing})" for name, flag in recap.flags.items() if flag.missing]
    line("Left out", ", ".join(hidden) or "nothing")
    print("\nWatch time is an estimate. Nothing was saved.")


def _hours(seconds: int | None) -> str:
    return "unknown" if seconds is None else f"about {seconds / 3600:,.1f} hours"


def _report(history: PlaybackHistory) -> None:
    window, events = history.window, history.in_year
    kinds = Counter(e.kind for e in events)

    def day(when: datetime) -> str:
        return f"{when.astimezone(window.zone):%Y-%m-%d}"

    print(f"\nVideo activity in {window.year} ({window.zone.key})")
    print(f"  Starts logged   {kinds[EventKind.START]:,}")
    print(f"  Stops logged    {kinds[EventKind.STOP]:,}")
    print(f"  People          {len({e.user_id for e in events}):,}")
    print(f"  Different items {len({e.item_id for e in events if e.item_id}):,}")
    print(f"  First and last  {day(events[0].at)} to {day(events[-1].at)}")
    if not history.covers_year_start:
        print(f"  Partly covered: the activity log starts on {day(history.source_start)}.")
    print("\nThese are raw log entries, not play counts. Nothing was saved.")


def _printable(text: str) -> str:
    """Drop control characters, which a server could use to rewrite the terminal."""
    return "".join(c for c in text if c.isprintable())


if __name__ == "__main__":
    sys.exit(main())
