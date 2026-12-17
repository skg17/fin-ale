#!/usr/bin/env python3
"""Capture anonymised playback history samples from a live Jellyfin server.

Reads Jellyfin's own activity log, plus the Playback Reporting plugin if installed.

Read-only: sends GET requests and hard-coded SELECT statements, nothing else.
The API key is typed at a hidden prompt, held in memory, and never written or
printed. Real names, ids and the server address are replaced before saving.

Writes:
  tests/fixtures/activity_log/*.json         anonymised samples
  tests/fixtures/playback_reporting/*.json   the same, if the plugin is installed
  .local/findings.json                       counts only, git-ignored

Existing samples are kept, so documented results stay valid. Add --refresh-samples
to replace them.

Standard library only. Run: python3 tools/capture_fixtures.py
"""
import datetime as dt
import getpass
import json
import random
import re
import secrets
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures" / "playback_reporting"
ACTIVITY = ROOT / "tests" / "fixtures" / "activity_log"
LOCAL = ROOT / ".local"
PLUGIN_ID = "5c53438191a343cb907a35aa02eb9d2c"
SAMPLE_ROWS = 60
COLUMNS = ("rowid, DateCreated, UserId, ItemId, ItemType, ItemName, "
           "PlaybackMethod, ClientName, DeviceName, PlayDuration")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Following a redirect would resend the key, possibly to another host."""
    def redirect_request(self, *_args, **_kwargs):
        return None


class Server:
    def __init__(self, base, key):
        self.base, self._key = base.rstrip("/"), key
        self._open = urllib.request.build_opener(NoRedirect).open

    def call(self, path, params=None, body=None, auth="header"):
        """Return (status, parsed JSON or None). Never raises on HTTP errors."""
        url = self.base + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        headers = {"Accept": "application/json"}
        if auth == "header":
            headers["Authorization"] = f'MediaBrowser Token="{self._key}"'
        elif auth == "legacy":
            headers["X-Emby-Token"] = self._key
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers)
        try:
            with self._open(req, timeout=60) as res:
                status, raw = res.status, res.read()
        except urllib.error.HTTPError as err:
            return err.code, None
        try:
            return status, json.loads(raw)
        except ValueError:
            return status, None

    def sql(self, query):
        if not query.lstrip().upper().startswith("SELECT"):
            raise ValueError("read-only")
        status, out = self.call("/user_usage_stats/submit_custom_query",
                                body={"CustomQueryString": query, "ReplaceUserId": False})
        if status != 200 or out is None:
            raise RuntimeError(f"custom query returned HTTP {status}")
        if "Error Running Query" in (out.get("message") or ""):
            raise RuntimeError("custom query was rejected by SQLite")
        return out


class Anonymiser:
    def __init__(self):
        self.maps = {}
        self.ids = {}
        # Whole weeks, so weekday and time of day keep their shape.
        self.shift = dt.timedelta(weeks=random.randint(4, 40))

    def label(self, kind, value):
        table = self.maps.setdefault(kind, {})
        return table.setdefault(value, f"{kind} {len(table) + 1}")

    def id(self, value):
        key = str(value).replace("-", "").lower()
        return self.ids.setdefault(key, secrets.token_hex(16))

    def date(self, text):
        match = re.match(r"(\d{4}-\d\d-\d\d)(.*)", text, re.S)
        if not match:
            return "REDACTED"
        return (dt.date.fromisoformat(match[1]) - self.shift).isoformat() + match[2]

    def item(self, kind, name):
        if kind == "Episode":
            match = re.match(r"(.*?) - (s\d+e\d+) - ", name, re.S)
            if match:
                return f"{self.label('Show', match[1])} - {match[2]} - {self.label('Episode', name)}"
        if kind == "Audio":
            artist, sep, rest = name.partition(" - ")
            album = rest[rest.rfind("(") + 1:].rstrip(")") if "(" in rest else ""
            if sep:
                return (f"{self.label('Artist', artist)} - {self.label('Track', name)} "
                        f"({self.label('Album', artist + album)})")
        # Never pass an unrecognised type through: it could be anything.
        prefix = kind if kind in ("Movie", "Episode", "Audio", "Video", "TvChannel") else "Item"
        return self.label(prefix, name)

    def row(self, row):
        rowid, date, user, item, kind, name, method, client, device, duration = row
        return [rowid, self.date(date), self.id(user), self.id(item), kind,
                self.item(kind, name), method, self.label("Client", client),
                self.label("Device", device), duration]


def save(name, payload, folder=FIXTURES):
    if (folder / name).exists() and "--refresh-samples" not in sys.argv:
        print(f"  kept existing {name}")
        return
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    print(f"  saved {name}")


def chunks(seq, size):
    for i in range(0, len(seq), size):
        yield seq[i:i + size]


def parse_date(text):
    return dt.datetime.fromisoformat(text[:19])


def main():
    print("Read-only capture. The key is hidden as you type and is never saved.\n")
    base = input("Jellyfin URL (e.g. http://192.168.1.10:8096): ").strip()
    if not re.match(r"https?://", base):
        sys.exit("The URL needs to start with http:// or https://")
    server = Server(base, getpass.getpass("Admin API key (hidden): ").strip())
    anon, found = Anonymiser(), {}

    status, info = server.call("/System/Info")
    if status != 200 or not info:
        sys.exit(f"Could not sign in (HTTP {status}). Check the URL and the key. "
                 "Redirects are not followed, so use the final address.")
    found["server_version"] = info.get("Version")

    _, plugins = server.call("/Plugins")
    plugin = next((p for p in plugins or []
                   if str(p.get("Id", "")).replace("-", "").lower() == PLUGIN_ID), None)
    capture_activity_log(server, anon, found)
    if plugin is None:
        print("Playback Reporting is not installed or not loaded; skipping it.")
    else:
        capture_plugin(server, anon, plugin, found)

    LOCAL.mkdir(exist_ok=True)
    (LOCAL / "findings.json").write_text(json.dumps(found, indent=2) + "\n")
    print("\nFindings (counts only):\n" + json.dumps(found, indent=2))
    print("\nDone. You can now delete the API key in Jellyfin.")


def capture_plugin(server, anon, plugin, found):
    found["plugin_version"], found["plugin_status"] = plugin.get("Version"), plugin.get("Status")

    path = "/user_usage_stats/type_filter_list"
    found["auth"] = {mode: server.call(path, auth=mode)[0]
                     for mode in ("none", "header", "legacy")}

    _, config = server.call("/System/Configuration/playback_reporting")
    if config:
        found["retention_months"] = config.get("MaxDataAge")
        found["backup_path_set"] = bool(config.get("BackupPath"))
        save("plugin_config.json", {**config, "BackupPath": "REDACTED" if config.get("BackupPath") else ""})

    print("Reading history...")
    rows, last = [], 0
    while True:
        page = server.sql(f"SELECT {COLUMNS} FROM PlaybackActivity "
                          f"WHERE rowid > {int(last)} ORDER BY rowid LIMIT 2000")["results"]
        rows += page
        if len(page) < 2000:
            break
        last = page[-1][0]
    clock = server.sql("SELECT datetime('now') AS utc, datetime('now', 'localtime') AS local")
    utc, local = clock["results"][0]
    found["server_utc_offset_hours"] = round((parse_date(local) - parse_date(utc)).total_seconds() / 3600, 2)

    _, users = server.call("/user_usage_stats/user_list")
    users = users or []
    known = {u["id"] for u in users}
    analyse(rows, known, parse_date(local), found)
    found["items"] = library_check(server, rows)

    save("custom_query_empty.json", server.sql("SELECT * FROM PlaybackActivity WHERE 1 = 0"))
    save("user_list.json", [{**u, "name": anon.label("User", u["name"]), "id": anon.id(u["id"])}
                            for u in users])
    _, types = server.call(path)
    save("type_filter_list.json", types)
    if rows:
        capture_samples(server, anon, rows, types or [], found)


def log_parts(entry):
    """(title, device) from the English sentence, or None in other languages."""
    match = re.match(r".*? (?:is playing|has finished playing) (.*) on (.*)$", entry["Name"], re.S)
    return match.groups() if match else None


def capture_activity_log(server, anon, found):
    print("Reading Jellyfin's activity log...")
    _, config = server.call("/System/Configuration")
    _, tasks = server.call("/ScheduledTasks")
    clean = next((x for x in tasks or [] if x.get("Key") == "CleanActivityLog"), None)
    entries, start = {}, 0
    while True:
        status, page = server.call("/System/ActivityLog/Entries", {
            "startIndex": start, "limit": 1000, "type": "Playback",
            "sortBy": "DateCreated", "sortOrder": "Ascending"})
        if status != 200 or page is None:
            found["activity_log"] = {"http_status": status}
            return
        batch = page.get("Items", [])
        # Filter again here in case an older server ignores the type parameter.
        entries.update({e["Id"]: e for e in batch if "Playback" in e["Type"]})
        start += len(batch)
        if not batch or start >= page.get("TotalRecordCount", 0):
            break
    log = sorted(entries.values(), key=lambda e: (e["Date"], e["Id"]))
    ids = sorted({e["ItemId"].replace("-", "").lower() for e in log if e.get("ItemId")})
    print("Looking up library details...")
    library, failed = {}, 0
    for batch in chunks(ids, 40):
        status, out = server.call("/Items", {"ids": ",".join(batch), "fields": "Genres"})
        failed += status != 200
        library.update({plain_id(i["Id"]): i for i in (out or {}).get("Items", [])})
    runtime = {i: item.get("RunTimeTicks") for i, item in library.items()}
    titles, titles_ok = library_titles(server)

    months, types, pending = {}, {}, {}
    paired = replaced = orphan_stops = over_runtime = with_runtime = over_6h = unreadable = 0
    for e in log:
        types[e["Type"]] = types.get(e["Type"], 0) + 1
        item, parts = (e.get("ItemId") or "").replace("-", "").lower(), log_parts(e)
        unreadable += parts is None
        key = (e["UserId"], item or (parts and parts[0]), parts and parts[1])
        when = parse_date(e["Date"])
        if not e["Type"].endswith("Stopped"):
            month = months.setdefault(e["Date"][:7], {"starts": 0, "with_item_id": 0})
            month["starts"] += 1
            month["with_item_id"] += bool(item)
            replaced += key in pending
            pending[key] = when
        elif key in pending:
            seconds = (when - pending.pop(key)).total_seconds()
            paired += 1
            over_6h += seconds > 21600
            if runtime.get(item):
                with_runtime += 1
                over_runtime += seconds > 1.1 * runtime[item] / 10_000_000
        else:
            orphan_stops += 1
    found["activity_log"] = {
        "entries": len(log), "by_type": types, "by_month": months,
        "oldest": log[0]["Date"][:10] if log else None,
        "newest": log[-1]["Date"][:10] if log else None,
        "start_stop_pairs": paired, "starts_without_stop": replaced + len(pending),
        "stops_without_start": orphan_stops, "unreadable_sentences": unreadable,
        "pairs_over_6h": over_6h, "pairs_with_runtime": with_runtime,
        "pairs_over_110pct_of_runtime": over_runtime,
        "distinct_item_ids": len(ids), "still_in_library": len(runtime),
        "retention_days_setting": (config or {}).get("ActivityLogRetentionDays"),
        "cleanup_task_found": clean is not None,
        "cleanup_task_triggers": len(clean.get("Triggers") or []) if clean else None,
        "cleanup_last_run": ((clean or {}).get("LastExecutionResult") or {}).get("EndTimeUtc"),
    }
    found["metric_check"] = {"failed_lookup_batches": failed, "title_list_complete": titles_ok,
                             **metric_check(log, library, titles)}

    def clean_entry(e):
        title, device = log_parts(e) or (e["Name"], "unknown")
        verb = "has finished playing" if e["Type"].endswith("Stopped") else "is playing"
        out = {"Id": e["Id"], "Type": e["Type"], "Date": anon.date(e["Date"]),
               "UserId": anon.id(e["UserId"]), "Severity": e.get("Severity"),
               "Name": f"{anon.label('User', e['UserId'])} {verb} {anon.label('Item', title)} "
                       f"on {anon.label('Device', device)}"}
        if e.get("ItemId"):
            out["ItemId"] = anon.id(e["ItemId"])
        return out

    # Newest plus oldest, since entries may have changed shape between server versions.
    sample = log if len(log) <= SAMPLE_ROWS else log[:SAMPLE_ROWS // 2] + log[-SAMPLE_ROWS // 2:]
    save("entries.json", {"Items": [clean_entry(e) for e in sample],
                          "TotalRecordCount": len(sample), "StartIndex": 0}, ACTIVITY)


def plain_id(value):
    return (value or "").replace("-", "").lower()


def library_titles(server):
    """(every show and movie in the library, whether the whole list was read)."""
    out, start = [], 0
    while True:
        status, page = server.call("/Items", {
            "recursive": "true", "includeItemTypes": "Series,Movie", "fields": "Genres",
            "sortBy": "SortName", "startIndex": start, "limit": 500})
        if status != 200 or page is None:
            return out, False
        batch = page.get("Items", [])
        out += batch
        start += len(batch)
        if not batch or start >= page.get("TotalRecordCount", 0):
            return out, True


def video_sessions(log, details):
    """One session per start, ended by the rules in docs/metrics.md."""
    sessions, next_stop, next_on_device, next_of_item = [], {}, {}, {}
    for e in reversed(log):
        if not e["Type"].startswith("VideoPlayback"):
            continue
        title, device = log_parts(e) or (e["Name"], None)
        user, item, when = e["UserId"], plain_id(e.get("ItemId")) or title, parse_date(e["Date"])
        if e["Type"].endswith("Stopped"):
            next_stop[user, item, device] = when
            continue
        runtime = details[item]["runtime"]
        stop, restarts = next_stop.get((user, item, device)), (
            next_of_item.get((user, item)), next_on_device.get((user, device)) if device else None)
        # A stop after the runtime still shows the item was finished.
        stopped = stop if stop and all(t is None or stop <= t for t in restarts) else None
        ends = [(t, why) for t, why in (
            (next_stop.get((user, item, device)), "stop"),
            (next_of_item.get((user, item)), "restart"),
            (next_on_device.get((user, device)) if device else None, "next start"),
            (when + dt.timedelta(seconds=runtime) if runtime else None, "runtime")) if t]
        end, why = min(ends, key=lambda x: x[0]) if ends else (None, "none")
        if end and not runtime and (end - when).total_seconds() > 4 * 3600:
            end, why = None, "over 4 hours"
        sessions.append({"user": user, "item": item, "start": when, "end": end, "why": why,
                         "stopped": stopped, "runtime": runtime})
        next_of_item[user, item] = when
        if device:
            next_on_device[user, device] = when
    return sessions[::-1]


def restart_gap(old, new):
    """Seconds between two sessions of one item, or None if the first was finished."""
    if (old["stopped"] and old["runtime"]
            and (old["stopped"] - old["start"]).total_seconds() >= 0.9 * old["runtime"]):
        return None
    unsure = old["end"] is None or (old["why"] == "restart" and not old["runtime"])
    return max(0, (new["start"] - (old["start"] if unsure else old["end"])).total_seconds())


def merge_plays(sessions, gap_minutes):
    plays, last = [], {}
    for s in sessions:
        play = last.get((s["user"], s["item"]))
        gap = restart_gap(play[-1], s) if play else None
        if gap is not None and gap <= gap_minutes * 60:
            play.append(s)
        else:
            play = last[s["user"], s["item"]] = [s]
            plays.append(play)
    return plays


def play_seconds(play):
    """Estimated watch time, or None when no session has a usable end."""
    total, reached = 0, None
    for s in play:
        if s["end"]:
            start = max(s["start"], reached) if reached else s["start"]
            total += max(0, (s["end"] - start).total_seconds())
            reached = max(s["end"], reached) if reached else s["end"]
    if reached is None:
        return None
    return min(total, play[0]["runtime"]) if play[0]["runtime"] else total


def item_details(log, library, titles):
    """Kind, runtime and genres for each watched video, by the rules in docs/metrics.md."""
    names = {}
    for e in log:
        if e["Type"].startswith("VideoPlayback"):
            title = (log_parts(e) or (e["Name"],))[0]
            names[plain_id(e.get("ItemId")) or title] = title
    shows, movies, prefixes = {}, {}, {}
    for t in titles:
        table = shows if t.get("Type") == "Series" else movies
        table.setdefault(t.get("Name"), []).append(t)
    show_by_id = {plain_id(t["Id"]): t for group in shows.values() for t in group}
    for item, title in names.items():
        if " - " in title:
            prefixes.setdefault(title.split(" - ")[0], set()).add(item)

    def seconds(entry):
        return (entry.get("RunTimeTicks") or 0) / 10_000_000 or None

    details = {}
    for item, title in names.items():
        entry, prefix = library.get(item), title.split(" - ")[0]
        runtime, genres = None, []
        if entry:
            kind = {"Movie": "movie", "Episode": "episode"}.get(entry.get("Type"), "other")
            runtime, genres = seconds(entry), entry.get("Genres") or []
            if kind == "episode":
                genres = show_by_id.get(plain_id(entry.get("SeriesId")), {}).get("Genres") or genres
        elif len(movies.get(title, [])) == 1:
            kind, match = "re-added movie", movies[title][0]
            runtime, genres = seconds(match), match.get("Genres") or []
        elif " - " not in title:
            kind = "deleted movie"
        elif prefix in shows:
            kind = "deleted episode, show in library"
            if len(shows[prefix]) == 1:
                genres = shows[prefix][0].get("Genres") or []
        elif len(prefixes[prefix]) > 1:
            kind = "deleted episode, show gone"
        else:
            kind = "unknown"
        details[item] = {"kind": kind, "runtime": runtime, "genres": genres}
    return details


GAP_BUCKETS = ((2, "under 2 min"), (5, "2-5 min"), (10, "5-10 min"), (20, "10-20 min"),
               (30, "20-30 min"), (45, "30-45 min"), (60, "45-60 min"), (120, "1-2 h"),
               (240, "2-4 h"), (480, "4-8 h"), (1440, "8-24 h"), (10080, "1-7 days"))


def metric_check(log, library, titles):
    """Counts that show whether docs/metrics.md holds up on the whole history."""
    details = item_details(log, library, titles)
    sessions = video_sessions(log, details)
    gaps, last = dict.fromkeys([label for _, label in GAP_BUCKETS] + ["over 7 days", "finished first"], 0), {}
    ends = {}
    for s in sessions:
        ends[s["why"]] = ends.get(s["why"], 0) + 1
        old = last.get((s["user"], s["item"]))
        last[s["user"], s["item"]] = s
        if old:
            gap = restart_gap(old, s)
            label = "finished first" if gap is None else next(
                (name for limit, name in GAP_BUCKETS if gap < limit * 60), "over 7 days")
            gaps[label] += 1

    def summary(plays):
        timed = [(p, play_seconds(p)) for p in plays]
        kept = [(p, secs) for p, secs in timed if secs is None or secs >= 120]
        hours = sum(secs or 0 for _, secs in kept) / 3600
        kinds = {}
        for p, secs in kept:
            row = kinds.setdefault(details[p[0]["item"]]["kind"], {"plays": 0, "hours": 0})
            row["plays"] += 1
            row["hours"] += (secs or 0) / 3600
        with_genres = sum(secs or 0 for p, secs in kept if details[p[0]["item"]]["genres"]) / 3600
        return {
            "plays": len(kept), "too_short": len(timed) - len(kept),
            "plays_with_watch_time": sum(secs is not None for _, secs in kept),
            "hours": round(hours, 1),
            "genre_share_of_hours": round(with_genres / hours, 2) if hours else None,
            "by_kind": {k: {"plays": v["plays"], "hours": round(v["hours"], 1)}
                        for k, v in sorted(kinds.items())},
        }

    plays, years = merge_plays(sessions, 30), {}
    for p in plays:
        years.setdefault(str(p[0]["start"].year), []).append(p)
    return {
        "sessions": len(sessions), "session_ends": ends, "restart_gaps": gaps,
        "plays_by_merge_gap_minutes": {str(m): len(merge_plays(sessions, m))
                                       for m in (0, 10, 30, 60, 120, 240, 1440)},
        "all_history": summary(plays), "by_year_utc": {y: summary(p) for y, p in years.items()},
    }


def analyse(rows, known, now, found):
    durations = [int(r[9] or 0) for r in rows]
    dates = [parse_date(r[1]) for r in rows]
    by_pair, keys, types = {}, {}, {}
    for r, when, secs in zip(rows, dates, durations):
        by_pair.setdefault((r[2], r[3]), []).append((when, secs))
        keys[(r[1], r[2], r[3])] = keys.get((r[1], r[2], r[3]), 0) + 1
        types[r[4]] = types.get(r[4], 0) + 1
    resumed = 0
    for plays in by_pair.values():
        plays.sort()
        for (a, secs), (b, _) in zip(plays, plays[1:]):
            resumed += (b - a).total_seconds() - secs < 6 * 3600
    found["rows"] = {
        "total": len(rows),
        "by_type": types,
        "oldest_age_days": (now - min(dates)).days if dates else None,
        "newest_age_days": (now - max(dates)).days if dates else None,
        "in_current_year": sum(d.year == now.year for d in dates),
        "from_removed_users": sum(r[2] not in known for r in rows),
        "dashed_user_ids": sum("-" in (r[2] or "") for r in rows),
        "exact_duplicates": sum(n - 1 for n in keys.values()),
        "user_item_pairs_with_repeats": sum(len(p) > 1 for p in by_pair.values()),
        "repeat_rows_within_6h_of_previous": resumed,
    }
    found["duration_seconds"] = {
        "zero": durations.count(0),
        "under_60": sum(0 < d < 60 for d in durations),
        "over_6h": sum(d > 21600 for d in durations),
        "max": max(durations, default=None),
    }


def library_check(server, rows):
    """How many watched ids the library still resolves, and how far plays got."""
    ids = sorted({r[3] for r in rows if r[3]})
    runtime, failed = {}, 0
    for batch in chunks(ids, 40):
        status, out = server.call("/Items", {"ids": ",".join(batch)})
        if status != 200 or not out:
            failed += len(batch)
            continue
        for item in out.get("Items", []):
            runtime[item["Id"].replace("-", "").lower()] = item.get("RunTimeTicks")
    ratios = [int(r[9] or 0) * 10_000_000 / runtime[r[3]] for r in rows if runtime.get(r[3])]
    return {
        "distinct": len(ids), "still_in_library": len(runtime), "lookup_failed": failed,
        "missing": len(ids) - len(runtime) - failed,
        "plays_under_10pct": sum(x < .1 for x in ratios),
        "plays_10_to_90pct": sum(.1 <= x < .9 for x in ratios),
        "plays_90_to_110pct": sum(.9 <= x <= 1.1 for x in ratios),
        "plays_over_110pct": sum(x > 1.1 for x in ratios),
    }


def capture_samples(server, anon, rows, types, found):
    sample = server.sql(f"SELECT {COLUMNS} FROM PlaybackActivity ORDER BY rowid DESC LIMIT {SAMPLE_ROWS}")
    sample["results"] = [anon.row(r) for r in sample["results"]]
    save("custom_query_rows.json", sample)

    offset = found["server_utc_offset_hours"]
    newest = max(rows, key=lambda r: r[1])
    day, user = newest[1][:10], newest[2]
    expected = sum(r[1][:10] == day and r[2] == user for r in rows)
    get_items = f"/user_usage_stats/{urllib.parse.quote(user)}/{day}/GetItems"
    _, items = server.call(get_items, {"filter": ",".join(types), "timezoneOffset": offset})
    _, unfiltered = server.call(get_items, {"timezoneOffset": offset})
    _, default_tz = server.call(get_items, {"filter": ",".join(types)})
    items = items or []
    by_row = {r[0]: r[1] for r in rows}
    found["get_items"] = {
        "expected_rows": expected, "with_server_offset": len(items),
        "without_filter": len(unfiltered or []), "without_offset": len(default_tz or []),
        "newest_time_matches_database": bool(items) and items[-1]["Time"] ==
            parse_date(by_row[items[-1]["RowId"]]).strftime("%I:%M %p").lstrip("0"),
    }
    save("get_items.json", [{**i, "Id": anon.id(i["Id"]), "Name": anon.item(i["Type"], i["Name"]),
                             "Client": anon.label("Client", i["Client"]),
                             "Device": anon.label("Device", i["Device"])} for i in items[:10]])

    window = {"days": 30, "endDate": day, "timezoneOffset": offset}
    for path, name, kind in (("ItemType/BreakdownReport", "breakdown_item_type", None),
                             ("ClientName/BreakdownReport", "breakdown_client", "Client"),
                             ("GetTvShowsReport", "tv_shows_report", "Show"),
                             ("MoviesReport", "movies_report", "Movie")):
        _, report = server.call(f"/user_usage_stats/{path}", window)
        save(f"{name}.json", [{**r, "label": anon.label(kind, r["label"]) if kind else r["label"]}
                              for r in (report or [])[:10]])
    _, activity = server.call("/user_usage_stats/user_activity", window)
    save("user_activity.json", [{**u, "latest_date": anon.date(u["latest_date"]),
                                 "user_id": anon.id(u["user_id"]), "last_seen": "REDACTED",
                                 "user_name": anon.label("User", u["user_name"]),
                                 "item_name": anon.label("Item", u["item_name"]),
                                 "client_name": anon.label("Device", u["client_name"])}
                                for u in (activity or [])[:10]])


if __name__ == "__main__":
    try:
        main()
    except (urllib.error.URLError, TimeoutError, RuntimeError) as err:
        sys.exit(f"Stopped: {getattr(err, 'reason', err)}")
