# Fin-ale feature outline

Status: draft for UI mockups, 17 December 2026.

Fin-ale is a self-hosted yearly recap ("wrapped") for a Jellyfin server. It runs as a small
Python (FastAPI) web app next to the server, reads playback history, and turns one person's year
of watching into a set of recap screens they can save or share on purpose.

This outline lists every screen and state the app needs. Data facts come from
[playback-reporting-compatibility.md](playback-reporting-compatibility.md). Recap statistics are
only listed here; their exact definitions live in the metric document that is being written
separately, and that document wins where the two differ.

## 1. Principles that shape every screen

- **Admin-run, v1.** Reading playback history needs a Jellyfin administrator API key, so the person
  who sets Fin-ale up is a server admin. They pick which user's recap to make.
- **Activity log first.** The main source is Jellyfin's built-in activity log, which needs no plugin.
  The Playback Reporting plugin is an optional extra that gives more precise watch time.
- **Watch time is an estimate.** Every watch-time figure carries a visible "estimated" label, with a
  short explanation one tap away.
- **Nothing leaves the server unless the user says so.** No analytics, no cloud calls, no automatic
  sharing. Exports are files saved locally; sharing is a separate, explicit step.
- **Honest about gaps.** When data is missing, the recap says so instead of hiding it or guessing.

## 2. User flow at a glance

```
First run:
Welcome → Connect server → What we access → Check data sources → Setup guidance (if needed)
        → Choose user and year → Building recap (progress) → Recap screens → Export / Share

Returning:
Home (saved connection) → Choose user and year → Building recap → Recap screens
Settings and data clearing are reachable from every screen except the recap slideshow itself
(where they sit behind the exit button).
```

## 3. Screens

### 3.1 Welcome

Purpose: say what Fin-ale is and set expectations before asking for anything.

Shows:
- App name and one-line description: "Your year on Jellyfin, made from your own server's history."
- Three short points: runs on your own machine; reads your server's playback history; nothing is
  shared unless you choose to.
- Primary button: "Connect to Jellyfin".
- Link: "What does Fin-ale read?" (opens 3.3 as a sheet).

### 3.2 Connect to Jellyfin

Purpose: collect the server address and an admin API key, and test them.

Fields:
- **Server URL**, e.g. `http://jellyfin.local:8096`. Hint text about including the port.
- **Admin API key**, masked, with show/hide toggle. Helper text: "Create one in Jellyfin under
  Dashboard → API Keys. It needs to be an admin key."
- Inline note: "The key stays on this machine. It is never shown again or sent anywhere except your
  Jellyfin server." (Keys have no read-only scope and can control the whole server.)
- Button: "Test connection". Then "Continue" once the test passes.

Result states:
- **Testing**: spinner on the button, fields locked.
- **Success**: server name, Jellyfin version, number of users, green check.
- **Errors** (see 5.2): server unreachable, not a Jellyfin server, invalid key, key is not admin,
  unsupported Jellyfin version, TLS/certificate problem.

### 3.3 What Fin-ale accesses

Purpose: plain explanation of data access before anything is read. Shown in first run after a
successful connection, and available later from Settings.

Shows two lists.

**Fin-ale reads:**
- Jellyfin's activity log: when playback started and stopped, which user, which item, which device.
- The list of users (names and ids) so you can pick whose recap to make.
- Item details from your library: title, type, runtime, genres, series, artwork.
- If installed, the Playback Reporting plugin's history: seconds played, app and device name,
  and whether playback was direct or transcoded. Plus that plugin's retention setting.
- Server name and version.

**Fin-ale never:**
- Changes, deletes or cleans anything on your server. It only sends read requests.
- Runs Jellyfin's "Clean Activity Log" task or changes plugin settings (it may recommend changes
  for you to make yourself).
- Sends your data or key to any other service.

Button: "Got it, continue".

### 3.4 Check data sources

Purpose: show what history is available before the user picks a year. Runs automatically after
connecting; can be re-run from Settings.

Shows a card per source:

**Activity log** (always checked)
- Status: Available / Empty / Not readable.
- Oldest entry date and newest entry date ("History from 3 May 2025 to today").
- Number of playback entries found.
- Warning if a cleanup schedule is set on "Clean Activity Log" or the retention days would trim the
  year (see 3.5).

**Playback Reporting plugin** (optional)
- Status: Installed and usable / Not installed / Too old (needs v16 or later) / "Only the Reports
  plugin was found" (a different plugin with a similar name).
- Version, oldest row date.
- Retention setting (e.g. "Keeps 3 months") with a warning if it is not "Forever".

Footer: "Fin-ale will use: Activity log" or "Activity log + Playback Reporting for more precise
watch time". Button: "Continue".

### 3.5 Setup guidance

Purpose: help the admin keep enough history for next year's recap. Shown when a check in 3.4 finds
something worth fixing; can be skipped. Each item is advice with steps the admin does themselves in
Jellyfin; Fin-ale does not change server settings.

Possible guidance cards:
- **Activity log cleanup.** "Your activity log keeps history only N days if the Clean Activity Log
  task runs. It currently has no schedule, so history is kept. Don't run it manually, or set its
  retention to cover a full year." Variant when a schedule exists: "This task is scheduled and will
  remove history older than N days."
- **Install Playback Reporting (optional).** What it adds (more precise watch time, apps and
  devices), and that it only records from the day it is installed.
- **Playback Reporting retention.** "It keeps 3 months by default. Set it to Forever. '1 Year' is
  not enough: a recap made in January would already have lost last January."
- **Upgrade Playback Reporting.** Shown for versions before v16.
- **Reports plugin confusion.** "You have the Reports plugin, which is different from Playback
  Reporting. Fin-ale doesn't need Reports."

Each card: title, why it matters, steps, "Mark as done" / "Skip". Buttons at the bottom:
"Re-check" and "Continue anyway".

### 3.6 Home / Choose user and year

Purpose: pick whose recap and which year. This is the landing screen for returning users.

Shows:
- **User picker**: list of server users with avatar (or initial), name, and plays recorded in the
  selected year. Users with no plays are shown dimmed with "No plays in this year".
- **Household option**: "Whole household", which makes a combined recap across all users
  (mainly feeds the household total; exact scope set by the metric document).
- **Year picker**: years that have any history. Each shows coverage, e.g. "2026: history from
  3 May" when the year is only partly covered. The current year is labelled "so far".
- **Previously made recaps** for quick reopening (user, year, date made), each with "Open",
  "Rebuild" and "Delete".
- Button: "Make recap".
- Header links: Settings, server name and connection status.

### 3.7 Building recap (progress)

Purpose: show that work is happening while history is fetched and processed. May take a while on
servers with lots of history.

Shows:
- Progress bar with stages:
  1. Reading activity log (with entry count so far)
  2. Reading Playback Reporting history (only if used)
  3. Matching items in your library (with "N of M items")
  4. Working out watch time and plays
  5. Building your recap
- Short rotating tips or a teaser of the first finding when available (optional).
- "Cancel" button. Cancelling discards partial results.
- Failure state (see 5.2) with "Try again" and "Back".

### 3.8 Recap screens

Purpose: the recap itself, as a sequence of full-screen cards (story-style), with forward/back
navigation, keyboard arrows and swipe. A grid "overview" view shows all cards at once.

Every card has:
- Title, the main figure, supporting detail, and artwork where available.
- A small source/caveat line when relevant: "Estimated watch time", "Based on 8 months of history",
  "3 titles no longer in your library".
- Per-card actions: save this card as an image, hide this card from the export.

Card sequence (all statistics **subject to the metric definitions document**):

1. **Intro.** User name, year, server name, date range actually covered.
2. **Total watch time and plays.** Hours (estimated) and number of plays. Optional "that's about
   N days" conversion. Shows "Estimated" badge.
3. **Top movies.** Ranked list (e.g. top 5) with poster, title, year, play count and/or watch time.
4. **Top shows.** Ranked list with series artwork, episodes watched, watch time.
5. **Top episodes.** Most-replayed or most-watched episodes, with show name and episode number.
6. **Busiest month.** Chart of the 12 months with the peak highlighted.
7. **Busiest day.** Day of the week (and/or single busiest date) with a small chart.
8. **Busiest hour.** 24-hour clock chart with the peak hour, e.g. "Most of your watching started
   around 9 PM".
9. **Genres.** Top genres as a bar or share chart. Notes how many plays had no genre data.
10. **Fun comparisons.** Light comparisons, e.g. watch time in terms of flights or marathons, or
    versus last year when that year has data.
11. **Household total.** The whole server's combined watch time and plays for the year, with this
    user's share. Shows only aggregate figures for other users, never their titles.
12. **Outro / summary.** One-screen summary of the highlights, then buttons: "Export",
    "Share", "Back to home".

Cards are hidden automatically when they have no data (e.g. no shows watched), and the summary
mentions nothing about them.

Data source hint (optional, small): extra card details available only with Playback Reporting, such
as favourite app or device. Mark these as optional in mockups.

### 3.9 Export

Purpose: save the recap locally. Opened from the recap summary or a card.

Options:
- **Format**: Images (one PNG per card, as a zip or individual files) or PDF (all cards).
- **Size**: Story (9:16), Square (1:1), Landscape (16:9) for images.
- **Cards to include**: checklist, with hidden cards unchecked.
- **Privacy options**:
  - Show or hide the user's name.
  - Show or hide the server name.
  - Hide the household total card (on by default when exporting a single user's recap).
- Preview of the first card with the chosen options.
- Button: "Save to this computer". Result: file saved, with "Show file" and "Done".

Statement on screen: "Exports are made on this machine. Nothing is uploaded."

### 3.10 Share (explicit)

Purpose: share only when the user chooses to, and only what they choose.

v1 sharing works through files the user sends themselves:
- From the export result, "Share…" opens the system share sheet where supported, or copies the
  image to the clipboard.
- Before sharing, a confirmation shows exactly which cards and details will be included (titles,
  name, server name) with a "Share" button.
- No public links, no hosting, no social posting from Fin-ale itself.

If later versions add a shareable link, it would be a separate opt-in feature and should be mocked
separately.

### 3.11 Settings

Sections:

- **Connection**: server URL, server name and version, connection status, "Test again",
  "Change server", "Replace API key" (key never displayed, only "Key saved on DD MMM").
- **Data sources**: which sources are in use, oldest dates, "Re-check sources" (re-runs 3.4),
  toggle "Use Playback Reporting when available".
- **Recap preferences**: time zone used for busiest day/hour (defaults to server time zone),
  first day of week, minimum play length to count (if the metric doc makes it configurable),
  which cards are shown by default.
- **Appearance**: light/dark/system theme, units (hours or days and hours).
- **Privacy**: link to "What Fin-ale accesses" (3.3); statement that there is no telemetry.
- **Clear data** (see 3.12).
- **About**: version, licence, link to project source and docs.

### 3.12 Clear data

Purpose: remove what Fin-ale stores on its own machine. Never touches the Jellyfin server.

Options, each with a description and a confirmation dialog:
- **Delete saved recaps and cache.** Removes built recaps, fetched history and cached artwork.
- **Delete exported files folder** (if Fin-ale saves exports in its own folder).
- **Forget server connection.** Removes the URL and API key. Suggests revoking the key in Jellyfin
  (Dashboard → API Keys) too.
- **Clear everything.** All of the above, returns to the Welcome screen.

Confirmation text names what will be removed, says it cannot be undone, and says "Your Jellyfin
server and its history are not affected."

## 4. Data shown per screen

| Screen | Data |
| --- | --- |
| Connect | Server name, version, user count |
| Check data sources | Per source: status, version, oldest/newest date, entry count, retention setting, cleanup schedule |
| Choose user and year | Users (name, avatar, id), plays per user per year, years with history, coverage start per year, saved recaps |
| Building recap | Stage, entries read, items matched / total |
| Recap cards | Totals, ranked titles with artwork, monthly/daily/hourly counts, genres, comparisons, household aggregate, coverage and caveat notes |
| Export | Card list, format and size choices, privacy toggles, preview |
| Settings | Connection details (no key), sources, preferences, app version |

Item data comes from the playback entry first and the library second. Titles always come from the
history itself, so a title shows even if the item is gone. Artwork, genre and runtime only exist
when the item is still in the library.

## 5. Empty, error and limited-data states

### 5.1 Empty and limited data

| State | Where | What to show |
| --- | --- | --- |
| No history at all on the server | Check sources, Home | "No playback history found yet." Explain the activity log starts recording automatically; suggest coming back later. No "Make recap" button. |
| Selected user has no plays in the year | Home, Building | "Nothing watched in 2026 for Ann." Suggest another year or user. |
| Very little data (e.g. under a handful of plays) | Recap | Short recap: intro, totals and whatever cards have data, with "A quiet year" tone. |
| Year only partly covered | Year picker, Intro card, Total card | "Based on history from 3 May to 31 Dec." |
| Year in progress | Year picker, Intro | "2026 so far", with the date it was made. |
| Missing item metadata (item deleted or not matched) | Top lists, Genres | Show the title from history with a placeholder artwork tile and a small "no longer in library" marker. Genres card notes "N plays had no genre data". |
| Watch time is estimated | Total card, top lists, settings | "Estimated" badge. Explanation: "Worked out from when playback started and stopped, so pauses are included. Plays with no stop time count as plays but not towards watch time." With Playback Reporting: "More precise, from Playback Reporting, but pauses are still approximate." |
| Plays without a stop time | Total card note | "N plays had no end time and aren't counted in watch time." |
| Shared viewing | About / caveats | "When people watch together in one session, only the first person is recorded." |
| Playback Reporting history shorter than the year | Check sources, Total card | "Precise watch time from 1 Oct; earlier months use estimates." |
| Deleted users | User picker | Not listed, or shown as "Former user" in household totals only. |
| Comparison to last year unavailable | Fun comparisons | Hide that comparison silently. |

### 5.2 Errors

| Error | Where | Message and action |
| --- | --- | --- |
| Server unreachable | Connect, any later fetch | "Can't reach the server at this address." Check URL, port, network. "Try again". |
| Not a Jellyfin server | Connect | "This address answered, but it isn't a Jellyfin server." |
| Invalid API key | Connect | "Jellyfin didn't accept this key." Link to how to create one. |
| Key is not admin | Connect | "This key can't read the activity log. Fin-ale needs an admin API key in v1." |
| Unsupported server version | Connect | "Fin-ale needs Jellyfin X or later. Your server runs Y." (Minimum version to be confirmed; ItemId on playback entries is present from at least 10.9.) |
| Certificate problem | Connect | "The server's certificate isn't trusted." Option to fix in server setup; no silent bypass. |
| Activity log not readable | Check sources | Explain and link to admin key guidance. |
| Playback Reporting too old / unusable | Check sources | "Needs v16 or later. Fin-ale will use the activity log instead." Not blocking. |
| Fetch fails midway | Building | "Something went wrong while reading history." "Try again" keeps what was already fetched if possible. |
| Server changed since recap was made | Opening a saved recap | "Made on 12 Dec. Rebuild to include newer plays." |

## 6. Privacy statements (copy for the UI)

Short versions for screens; the full list lives on 3.3.

- "Fin-ale runs on your machine and only talks to your Jellyfin server."
- "Your API key is stored on this machine and never shown again or sent anywhere else."
- "Fin-ale only reads from Jellyfin. It never changes or deletes anything on your server."
- "No analytics, no tracking, no cloud."
- "Exports are saved on this computer. Nothing is shared unless you share it."
- "Household totals show combined numbers only, never what other people watched."
- "Admins can make recaps for any user on the server. Share a user's recap only with their
  permission." (Shown on the user picker.)
- "Clearing data removes Fin-ale's copies only. Your Jellyfin history stays as it is."

## 7. Out of scope for v1 (for mockup awareness)

- Non-admin users signing in to see only their own recap.
- Music recaps (the data exists, but the recap is about video in v1 unless the metric doc says
  otherwise).
- Hosted share links or social posting.
- Multiple servers at once.

## 8. Open points

- Final statistic definitions, top-list lengths and comparisons: from the metric document.
- Whether "Whole household" is its own recap or only the household card.
- Minimum supported Jellyfin version: the code requires 10.9, but only 12.4 has been tried live.
- Whether app/device and transcoding cards are in v1 (Playback Reporting only).
