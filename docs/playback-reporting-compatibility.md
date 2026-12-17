# Playback data sources and compatibility

Status, 17 December 2026: **activity log confirmed on one live Jellyfin 12.4 server. Playback Reporting
is read from source only.**
Sources are the [plugin at v19](https://github.com/jellyfin/jellyfin-plugin-playbackreporting/tree/v19)
(commit `814e507`) and [Jellyfin v12.4](https://github.com/jellyfin/jellyfin/tree/v12.4).
v19 is the newest plugin release in both the official repository and GitHub, and it
targets Jellyfin 12.0. The development server had the separate **Reports** plugin (v20) instead, which
reports on the media library. The names are easy to confuse, so setup should check for the plugin id
`5c534381-91a3-43cb-907a-35aa02eb9d2c` and say so when only Reports is present.

## Conclusion

Decided 17 December 2026: use **Jellyfin's built-in activity log** as the baseline source,
and **Playback Reporting** for more precise watch time when it is installed.

| | Activity log | Playback Reporting |
| --- | --- | --- |
| Needs a plugin | No | Yes |
| History | Since the server was set up, unless trimmed | Since the plugin was installed |
| Kept for | Indefinitely by default | **3 months by default** |
| Watch time | Estimated from start to stop, including pauses | Seconds played, excluding noticed pauses |
| App and transcoding | No | Yes |

## Activity log (no plugin)

`GET /System/ActivityLog/Entries`, admin only. Takes `startIndex`, `limit`, `minDate`, `maxDate`,
`type` (substring match), `sortBy` and `sortOrder`.

Jellyfin 10.9 to 10.11 only know `startIndex`, `limit` and `minDate`, always sort newest first, and ignore the
rest without an error (read from source, not run live). Fin-ale therefore repeats the type and date
filters itself.

- Useful types: `VideoPlayback`, `VideoPlaybackStopped`, `AudioPlayback`, `AudioPlaybackStopped`.
- Fields: `Id`, `Date`, `Type`, `UserId`, `ItemId`, `Name`. The server code has recorded `ItemId` on
  playback entries since at least 10.9.
- Title and device appear only inside `Name`, such as `Ann is playing Show - Title on TV`. The
  sentence follows the server's language, so use `ItemId` first and treat the text as a fallback.
- There is no session id. Pair each start with the next stop for the same user, item and device.
  A crash or lost connection can leave a start with no stop, so cap estimates at the item's runtime.
- Very short plays are logged too, and only the first user in a shared session is recorded.
- Deleted items keep their title in `Name`, but `/Items` no longer finds them.
- `ActivityLogRetentionDays` defaults to 30, but only applies when the "Clean Activity Log" task
  runs, and that task has **no schedule by default** (checked in 10.9 to 12.4). Running it once
  would delete everything older than the setting.

### Live results (one server, about 20 months of history)

- Every playback start had an `ItemId`, and all sentences parsed as English.
- The cleanup task had no schedule and had never run, so history went well past 30 days.
- About 77% of starts had a matching stop.
- There were far more video stops than starts. In the 60-entry sample, 11 of the 12 unmatched stops
  were repeats of an earlier stop, from 1 second to 21 hours later. Use the first stop and ignore repeats.
- Of the pairs whose runtime was known, 22% lasted more than 110% of the item's runtime.
- Only about half of the distinct items were still found in the library.

Rules for Fin-ale:

1. Count plays from starts, never from stops. Merge restarts of the same item close together.
2. End a play at the first stop, the next start by that user on that device, or the item's runtime,
   whichever comes first.
3. With no stop and no runtime, count the play but leave its watch time out.
4. Label watch time as an estimate.
5. Titles must work without a library match. Genre and artwork will be missing for those items.

The **Reports** plugin shows this same log under `Reports/Activities`. Fin-ale should read it directly,
so users don't need that plugin.

# Playback Reporting plugin

## Authentication

- Every plugin endpoint requires an administrator. A Jellyfin API key counts as one.
  Plugin versions before v16 did not enforce this, so require v16 or later.
- Send `Authorization: MediaBrowser Token="<key>"`.
- `X-Emby-Token` and `?api_key=` only work if the server has legacy authorization enabled, and
  it is off by default in 12.4. `?ApiKey=` still works, but avoid it because URLs end up in logs.
- API keys have no read-only scope. A key can control the whole server, so it must stay server-side.

## Available fields

One table, `PlaybackActivity`, with one row per playback session:

| Field | Notes |
| --- | --- |
| `rowid` | SQLite row number. Usable for paging, but not a permanent id |
| `DateCreated` | Server local time with no offset, about 20 seconds after playback began |
| `UserId`, `ItemId` | 32 hex characters, no dashes |
| `ItemType` | `Movie`, `Episode`, `Audio` and so on |
| `ItemName` | Text saved at play time. Episodes: `Show - s01e02 - Title`. Music: `Artist - Track (Album)` |
| `PlaybackMethod` | `DirectPlay`, `DirectStream`, `Transcode (v:… a:…)` or `na` |
| `ClientName`, `DeviceName` | App name and device name |
| `PlayDuration` | Seconds played, excluding pauses the plugin noticed |

Genre, runtime, artwork and series id are not stored. They need a `/Items` lookup.

## Endpoints (under `/user_usage_stats`)

| Endpoint | Use |
| --- | --- |
| `POST submit_custom_query` | **Recommended.** Raw rows for any date range |
| `GET user_list` | Current users, plus `in_list` for those ignored in reports |
| `GET type_filter_list` | Item types present |
| `GET {userId}/{yyyy-MM-dd}/GetItems` | One user, one day per call. Empty unless `filter` lists types |
| `GET PlayActivity`, `HourlyReport`, `DurationHistogramReport` | Totals. Also need `filter` |
| `GET {column}/BreakdownReport`, `GetTvShowsReport`, `MoviesReport`, `user_activity` | Totals by group |

Never call `user_manage/*`, `load_backup` or `save_backup`. The first two change data
despite being GET requests, and `save_backup` writes a file and can delete old backups.

The custom query body is `{"CustomQueryString": "SELECT …", "ReplaceUserId": false}`:

- It runs **any** SQL, including deletes. Fin-ale must only send fixed `SELECT` statements
  with strictly validated values, and never SQL containing raw user input.
- The response key is misspelled `colums`, and every value is a string.
- No rows gives an empty `colums` list. SQL errors return HTTP 200 with the error in `message`.
- The query text is written to the server log.

## Dates

- Report endpoints take `days`, `endDate` and `timezoneOffset` (hours). Omitting the offset means
  UTC, which shifts the window on servers in other time zones. The conversion code also looks
  inconsistent between filtering and display. Filtering `DateCreated` directly avoids both.
- Stored times carry no offset, so the hour repeated when clocks go back is ambiguous, and
  changing the server's time zone makes older rows inconsistent.

## Behaviour to design around

| Case | What happens | What Fin-ale should do |
| --- | --- | --- |
| Under about 20 seconds | No row | Nothing |
| Partial play | A normal row with the seconds played, and no completed flag | Compare with the item's runtime |
| Pause | Excluded, but sampled at most every 20 seconds, so approximate | Treat durations as approximate |
| Stop and resume | A separate row each time | Merge nearby rows before counting a "play" |
| Repeat | A separate row. Looks the same as a resume | Use total seconds against runtime |
| Server stops mid-play | The row keeps its last saved duration, possibly 0 | Ignore zero-length rows |
| Watching together in one session | Only the first user is recorded | Document the limit |
| Deleted item | The row and its name survive, but `/Items` no longer finds the id | Fall back to `ItemName` |
| Re-added item | May get a new id, splitting its history | Consider matching on name |
| Deleted user | Rows stay until an admin prunes them. Reports say "Not Known" | Leave out or label |
| Before the plugin was installed | No data | Show the date coverage starts |

## Retention

- `MaxDataAge` is in months and **defaults to 3**. `-1` keeps everything and `0` deletes everything.
- A daily task, at midnight by default, permanently deletes older rows.
- Read it from `GET /System/Configuration/playback_reporting`.
- "1 Year" is also a trap: a recap made in January would already have lost early January of the previous year.
- Setup should check this value, recommend "Forever", and show the oldest available date.
- If the plugin finds an unexpected table layout at startup, it drops and recreates the table, losing all history.

## Still to confirm on a live server

Run `python3 tools/capture_fixtures.py`. It saves anonymised samples to
`tests/fixtures/` and counts to `.local/findings.json`, which is git-ignored.

- [x] Activity log: oldest entry, item id coverage, start and stop pairing, cleanup schedule
- [ ] Playback Reporting items below, once the plugin is installed
- [ ] Actual plugin version, and whether it matches the v19 behaviour above
- [ ] Response shapes, API key access and legacy header rejection
- [ ] Retention setting and oldest row
- [ ] Resumes, repeats, zero-length rows, deleted items and deleted users in real data
- [ ] `GetItems` time-zone behaviour
