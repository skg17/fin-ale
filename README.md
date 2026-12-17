# Fin-ale

A self-hosted yearly recap for [Jellyfin](https://jellyfin.org), made from your own server's history.

**Early development.** Fin-ale can connect to a server and read a year of its activity log, and has the
turn it into one person's recap on the command line. The recap pages are not built yet.

## Try it

Needs Python 3.11 or later, Jellyfin 10.9 or later, and an admin API key
(Jellyfin Dashboard → API Keys). It has only been run against a live Jellyfin 12.4 server.

```bash
python3 -m venv .venv
.venv/bin/pip install '.[dev]'
.venv/bin/fin-ale check --url http://jellyfin.local:8096
.venv/bin/fin-ale fetch --url http://jellyfin.local:8096 --year 2026 --timezone America/New_York
.venv/bin/fin-ale recap --url http://jellyfin.local:8096 --year 2026 --timezone America/New_York
```

`check` tests the connection. `fetch` also reads the year and prints counts of raw log entries,
which are not the recap's play counts. `recap` asks whose year to show, looks up what they played in the
library, and prints it. All three ask for the API key at a hidden prompt.

| Setting | Option | Environment variable |
| --- | --- | --- |
| Server address | `--url` | `FIN_ALE_URL` |
| Admin API key | none, on purpose | `FIN_ALE_API_KEY` |
| Time zone | `--timezone` | `FIN_ALE_TIMEZONE` |
| Trust a private certificate authority | `--ca-file` | |
| Skip certificate checks | `--insecure` | |
| Seconds to wait for a reply | `--timeout` | |

Prefer `--ca-file` to `--insecure`. With `--insecure`, or a plain `http://` address, someone on the
network path could read the key, so only use them on a network you trust.

## Privacy

- Fin-ale only sends read requests, and only to the address you give it. It ignores proxy settings
  and does not follow redirects, so the key cannot be passed on to another host.
- The server is identified before the key is sent.
- The key and the history are held in memory only. Neither is logged or written to disk.
- A Jellyfin API key has no read-only mode and can control the whole server. Treat it like a password.

## Development

```bash
.venv/bin/pytest
```

Tests run against `src` directly. Run the install command again to update the `fin-ale` command itself.
An editable install (`-e`) also works, but if macOS marks its `.pth` file as hidden, Python ignores it and
`fin-ale` stops with `No module named 'fin_ale'`.

| Module in `src/fin_ale` | Job |
| --- | --- |
| `config.py` | Connection settings and their validation |
| `jellyfin.py` | Client: server check, sign-in, error mapping |
| `httpx_transport.py` | Sends the client's requests from the command line |
| `history.py` | Year window, playback events, and the interface every history source implements |
| `activity_log.py` | Reads that history from Jellyfin's activity log |
| `library_source.py` | Reads people, shows, movies and played items from Jellyfin |
| `library.py` | Works out what was played: movie, episode, show, genres, deleted items |
| `plays.py` | Turns log entries into plays with estimated watch time |
| `recap.py` | One person's year as plain data |
| `errors.py` | Every failure a person can be shown |
| `cli.py` | The `fin-ale` command |
| `app.py` | FastAPI app. Only a health check so far |

Design notes are in [docs](docs): [features](docs/feature-outline.md),
[metric definitions](docs/metrics.md), [recap data](docs/recap-data.md) and
[data sources](docs/playback-reporting-compatibility.md).
