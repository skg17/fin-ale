# Recap data

What `build_recap` in [recap.py](../src/fin_ale/recap.py) returns: one person's year as plain data, for any
interface to display. What each figure means is defined in [metrics.md](metrics.md). This page describes the
fields.

```python
recap = build_recap(history, library, user_id, now=now, user_name="Sam", previous=last_year)
recap.model_dump_json()
```

| Input | What it is |
| --- | --- |
| `history` | The year's `PlaybackHistory`, with **everyone's** events |
| `library` | A `Library` holding every show and movie, plus each played item that still exists. `LibraryItem.from_jellyfin` reads one entry of Jellyfin's `/Items` answer |
| `user_id` | Whose recap, with or without dashes |
| `now` | The current time, with a time zone. The code never reads the clock itself |
| `user_name` | Optional, copied into the result |
| `previous` | Optional `PlaybackHistory` for the year before, in the same time zone |

The same input always gives the same output. Nothing here uses the network, files or the clock.

## Conventions

- Times ending in `_seconds` are whole seconds. Each is rounded separately, so parts can differ from their
  total by a second or two.
- Shares are from 0 to 1. Dates are `YYYY-MM-DD` in the recap's time zone.
- `null` watch time means it can't be told. 0 means none.
- Months are 1 to 12, weekdays 1 (Monday) to 7 (Sunday), hours 0 to 23.
- Lists hold at most 5 entries, best first, except `top_genres`, which holds every genre.
- Titles and names are text from the server. Never insert them as HTML.

## Top level

| Field | Contents |
| --- | --- |
| `schema_version` | 1. Goes up when a field changes meaning or is removed |
| `year`, `time_zone` | Such as 2026 and `America/New_York` |
| `person` | `id` and `name` (`null` if not given) |
| `period` | See below |
| `plays` | Plays that started this year |
| `plays_with_time` | How many of those have watch time |
| `unknown_plays` | How many of those couldn't be identified, so are in no top list |
| `watch_seconds` | Estimated watch time within the year |
| `household` | See below |
| `top_movies`, `top_shows`, `top_episodes` | See below |
| `months` | All 12: `month`, `plays`, `watch_seconds`, and `coverage` by the log (`full`, `partial` or `none`) |
| `busiest_month` | `month`, `watch_seconds` |
| `busiest_date` | `date`, `watch_seconds` |
| `weekday_seconds` | 7 numbers, Monday first |
| `busiest_weekday` | `weekday`, `watch_seconds` |
| `hour_seconds` | 24 numbers, midnight first |
| `busiest_hour` | `hour`, `watch_seconds`. 20 means 8–9 PM |
| `genre_coverage` | Share of watch time that has genres |
| `top_genres` | `name`, `watch_seconds`, and `share` of the watch time that has genres, so shares add up to 1 |
| `comparisons` | Up to 3: `kind` and `value` |
| `flags` | See [Flags](#flags) |

### period

| Field | Contents |
| --- | --- |
| `first_day`, `last_day` | The part of the year the log covers |
| `log_starts` | The log's oldest date, which may be in an earlier year |
| `so_far` | The year isn't over |
| `complete` | The log covers the whole year and the year is over |

### household

Totals for everyone, deleted users included: `people`, `plays`, `plays_with_time`, `watch_seconds`, and
`person_share`, this person's share of the watch time. It never holds anyone else's titles.

### Top lists

| Field | Movies | Shows | Episodes |
| --- | --- | --- | --- |
| `title` | Yes | Yes | Yes |
| `plays`, `watch_seconds` | Yes | Yes | Yes |
| `in_library` | Yes | Yes | Yes |
| `item_id` | Yes | | Yes |
| `series_id` | | Yes | Yes |
| `year` | Yes | | |
| `episodes` | | Different episodes watched | |
| `show`, `season`, `number` | | | Yes |

The ids are for fetching artwork. They, `year`, `season` and `number` are `null` when the library doesn't have them.

### Comparisons

| `kind` | `value` |
| --- | --- |
| `last_year` | Change from last year: 0.12 is 12% more, -0.12 is 12% less |
| `days_non_stop` | Days |
| `moon_trips` | Trips to the Moon and back |
| `space_station_laps` | Laps of Earth. Left out when the other three all apply |

## Flags

`flags` has an entry for each of `plays`, `watch_seconds`, `household`, the top lists, `months`, every busiest
field, `weekday_seconds`, `hour_seconds`, `top_genres` and `comparisons`. Each has:

- `estimated`: true if the field holds watch time, which is always an estimate.
- `missing`: why the field is empty, or `null` if it isn't. Hide the card when this is set.
- `notes`: caveats to show beside the figure.

| `missing` | Meaning |
| --- | --- |
| `no_plays` | Nothing was played |
| `too_few_plays` | Fewer than 5 plays, so only totals are given |
| `no_watch_time` | No play has watch time |
| `none_watched` | No movies, shows or episodes to list |
| `no_repeats` | No episode was played twice |
| `few_genres` | Under 25% of watch time has genres |
| `under_one_hour` | Too little watch time to compare |

| `notes` | Meaning |
| --- | --- |
| `log_starts_late` | The log begins partway through the year |
| `year_not_over` | Figures are "so far" |
| `plays_without_time` | Some plays have no watch time, so the total may be low |
| `unknown_items` | Some plays couldn't be identified, and may belong in this list |
| `month_partly_covered` | The log covers only part of the busiest month |
| `some_without_genres` | Some watch time has no genres |

## Choices the definitions leave open

- **Still playing:** counted up to `now`, not to the end of the runtime.
- **Capped plays:** when merged sessions add up to more than the runtime, the earliest viewing is kept and the
  excess comes off the end. This decides which hour and day get the time.
- **Plays from last New Year's Eve:** they add this year's share of their watch time but no play. A show can
  therefore be listed with 0 plays.
- **Re-added episodes:** joined to the new item in the same way as movies.
- **Weekday ties:** Monday comes first.
