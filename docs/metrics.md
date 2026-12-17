# Metric definitions

Approved 17 December 2026. Every metric comes from Jellyfin's activity log (see
[playback sources](playback-reporting-compatibility.md)), and watch time is always shown as an estimate.
Item types, runtimes, series and genres come from a library lookup.

Checked against one server's full history on 17 December 2026. See [the results](#full-history-check).

## Approved choices

| Choice | Decision |
| --- | --- |
| Whose recap | One per person, plus a household total |
| Music | Left out, video only |
| Restart counted as the same play | Within 30 minutes |
| Too short to count | Under 2 minutes |
| Most watched | Shows by watch time, movies and episodes by plays |
| Busiest | Most watch time, not most plays |

## Counting rules

A **session** is one start entry in the log. A **play** is one or more sessions of the same item, merged.

1. **Start.** Each `VideoPlayback` entry opens a session. Stops never create one.
2. **End.** The session ends at the earliest of:
   - its first stop, matched on user, item and device. Later repeats of that stop are ignored.
   - the same user's next start on that device, or of that item on any device.
   - its start plus the item's runtime.
3. **Unknown runtime.** A stop or next start more than 4 hours after the start is not a usable end.
4. **No usable end.** The session counts towards plays and adds no watch time.
5. **Merge.** A restart of the same item by the same user joins the earlier play if it begins within
   30 minutes of that play's end. If there is no usable end, or the runtime is unknown and this restart is
   the only sign of an end, measure from its last start.
6. **Rewatch.** Do not merge if the earlier session was stopped at 90% or more of the runtime. A stop that
   came after the runtime counts too.
7. **Watch time.** Add up the play's sessions, counting any overlap once, and cap the total at the runtime.
8. **Too short.** After merging, drop plays with a known length under 2 minutes from both counts and time.
9. **Year.** A play belongs to the local date it started. Watch time is split at local midnight, so a
   New Year's Eve film adds time to both years.

The 4-hour limit exists because one sample session has no stop and the next start came 22 hours later.

**Why 30 minutes:** the sample has five restarts of the same item, after 0.7, 3.1 and 5.4 minutes, then 22.9
and 34.7 hours. Any gap from 6 minutes to 22 hours gives the same result. The full history
shows restarts thinning out steadily, with no sharp cutoff, so 30 minutes is a judgement that the data supports.

## Metrics

| Metric | Definition | Ties | When data is missing |
| --- | --- | --- | --- |
| Total watch time | Sum of play watch time, shown as "about 214 hours" | None | State how many plays had a usable end |
| Play count | Plays after merging and dropping short ones | None | Includes plays with no watch time |
| Top movies | Most plays per movie | Watch time, then title | Deleted movies keep their logged title |
| Top shows | Most watch time across a show's episodes | Plays, then title | Plays with no time still count in the tie-break |
| Top episodes | Most plays per episode | Watch time, then title | Hide if nothing was played twice |
| Busiest month | Calendar month with the most watch time | Earliest | Mark months only partly covered by the log |
| Busiest day | The single date, and the weekday, with the most watch time | Earliest | Hide if no play has watch time |
| Busiest time of day | Clock hour with the most watch time, such as 8–9 PM | Earliest | Hide if no play has watch time |
| Top genres | Share of watch time by genre | Name | Show the share of watch time that has genres. Hide below 25% |
| Fun comparisons | Total watch time against a fixed fact | None | Hide below 1 hour |

### Time zone

The log is in UTC. Use one named time zone per server, such as `America/New_York`, chosen at setup. Docker
containers usually run in UTC, so setup must ask. Convert before choosing a date or hour, and split sessions
at hour boundaries. The repeated autumn hour counts towards the same clock hour.

### Movies, shows and genres

- **Found in the library:** use Jellyfin's item type, series and genres. Episodes use their show's genres.
- **Deleted, title contains " - ":** Jellyfin logs episodes as `Show - Episode`. Treat the item as an episode if
  the first part matches a library show or appears on at least two different items. Otherwise its type is unknown.
- **Deleted, no " - ":** treat it as a movie. A deleted home video would be miscounted here.
- **Unknown type:** count it in totals and busiest times, but in no top list.
- **Re-added items:** join the old history to the new item when exactly one library item has the same title.
- **Several genres:** split the time equally between them, so shares add up to 100%.

### Fun comparisons

Show up to three:

- **Days non-stop:** watch time ÷ 24 hours.
- **Space station laps:** watch time ÷ 90 minutes, the time
  [one orbit takes](https://www.nasa.gov/learning-resources/for-kids-and-students/what-is-the-international-space-station-grades-5-8/).
- **Trips to the Moon and back:** watch time ÷ 195.3 hours, the length of
  [Apollo 11](https://www.nasa.gov/history/apollo-11-mission-overview/). Show from 98 hours.
- **Against last year:** only if the log covers both years in full. It replaces one of the others.

## Expected results for the sample

For `tests/fixtures/activity_log/entries.json`, which has no types, runtimes or genres:

- 26 sessions, 23 plays after merging, 21 after dropping two short ones (9 and 61 seconds).
- 7.7 hours, from 19 of 21 plays. Item 12 has 2 plays and every other item has 1.
- For User 1 (18 plays, 7.2 hours), busiest month is April 2026 in all three zones below.

| Time zone | Busiest date | Weekday | Hour |
| --- | --- | --- | --- |
| UTC | 14 April | Tuesday | 12–1 AM |
| New York | 13 April | Monday | 8–9 PM |
| Sydney | 14 April | Tuesday | 10–11 AM |

## Full history check

One server, about 20 months, 6,687 video sessions, from `tools/capture_fixtures.py`.

| Question | Result |
| --- | --- |
| Is 30 minutes a sensible gap? | Yes. Most quick restarts (853 of 1,233) come within 2 minutes. Using 60 minutes instead lowers the play count by 2%, and 24 hours lowers it by 20% |
| Can plays be sorted into movies and shows? | Yes. Only 1 of 4,855 plays was left unknown |
| How much watch time has genres? | 98% in 2026, 82% in 2025, when more items had since been deleted |
| How many plays have watch time? | 99.9% in 2026, 98.7% in 2025 |
| How many are under 2 minutes? | 599 of 5,454 merged plays, or 11% |

27% of sessions were ended by the runtime, because the stop was late or missing. Where it was missing, the full
runtime is counted without proof that it was watched, so watch time may run high.

These figures were captured before the script counted stops that came after the runtime as finished (rule 6).
Play counts may rise slightly on the next run.

## Edge cases

| Case | What Fin-ale does |
| --- | --- |
| Paused for a long time | Counts the pause, up to the runtime |
| App crashed, no stop, runtime known | Ends at the next start or the runtime, so it may count unwatched time |
| Late repeat of an old stop lands after a restart | Ends the new session too early. The log cannot tell the two apart |
| Fell asleep with autoplay on | Counts it |
| Same person on two devices, different items | Counts both, so a day can exceed 24 hours |
| Two people watching in one session | Counts only the first person, because Jellyfin logs only one |
| Deleted user | Left out of personal recaps, kept in the household total |
| Log starts partway through the year | Shows the start date and makes no comparison with last year |
| Recap made before 31 December | Says "so far" |
| Play crosses the year boundary | Reads one day either side of the year, then splits the time |
| Server not in English | Uses item ids. Deleted titles and devices need that language's sentence pattern |
| Device name not readable | Matches on user and item only |
| Below 5 plays | Shows totals only |

## Example recap

Names and numbers are invented.

> **Sam's 2026 so far**
>
> You watched for **about 214 hours** across **312 plays**.
>
> **Top shows:** Harbour Lights (41 hours), The Night Desk (28 hours), Small Orchard (19 hours)
>
> **Top movies:** Paper Comets (4 plays), The Long Ferry (3 plays), Winter Static (2 plays)
>
> **Top episode:** Harbour Lights, "The Storm" (3 plays)
>
> **Busiest month:** November, with 37 hours. **Biggest day:** Saturday 14 November, with 9 hours
>
> **Favourite time:** Sundays, and 8–9 PM
>
> **Top genres:** Drama 34%, Comedy 27%, Sci-Fi 21%, everything else 18%
>
> **That's the same as** 8.9 days non-stop, 143 laps of Earth on the space station, or 1.1 trips to the Moon and back.
>
> *Watch time is estimated from start and stop times, for 287 of 312 plays. Genres cover 61% of your watch time,
> because some titles are no longer in the library. Times are in New York time.*
