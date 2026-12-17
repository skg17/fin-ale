# Fin-ale

A yearly recap for [Jellyfin](https://jellyfin.org), made from your own server's history, in your own browser.

**Early development.** The website works from start to finish when run on your own computer. It isn't hosted
anywhere yet. The same recap can also be printed on the command line.

## Try the website

Needs Python 3.11 or later, Jellyfin 10.9 or later, and an admin API key.

```bash
python3 tools/build_site.py
python3 tools/serve_site.py
```

Then open <http://localhost:8765>. "See an example" shows an invented year, with no server needed. The first
build downloads Python for the browser (Pyodide, 15 MB) and checks it against pinned hashes.

Run like this, it reaches `http://` home addresses in any browser. A hosted copy can't do that in Safari or on
an iPhone or iPad, and the connect screen says so.

## Try the command line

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

- Fin-ale only sends read requests, and only to the address you give it. It does not follow redirects, so
  the key cannot be passed on to another host. The command line also ignores proxy settings.
- The server is identified before the key is sent.
- The key and the history are held in memory only. Neither is logged or written to disk.
- The website loads nothing from other sites. It stores a finished recap in the browser only if you press
  "Save in this browser", and "Clear data" removes it. Images are made in the page, never uploaded.
- A Jellyfin API key has no read-only mode and can control the whole server. Treat it like a password.

## Development

```bash
.venv/bin/pytest
node --test "tests/web/*.test.js"
.venv/bin/pylint src tools tests
```

Two slower layers run the built site in Pyodide and in Chrome. See [testing](docs/testing.md).

Run `tools/build_site.py` again after changing `web` or `src`, then reload the page.
`tools/make_example.py` remakes the example year.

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
| `browser.py` | What the website calls, inside the browser |
| `app.py` | FastAPI app. Only a health check so far |

| File in `web` | Job |
| --- | --- |
| `app.js` | The screens before and after the recap |
| `address.js` | Warns when a browser won't reach an address |
| `jellyfin.js` | Every request to the visitor's server |
| `worker.js`, `python.js` | Run the Python code in a web worker, and talk to it |
| `cards.js`, `paint.js`, `words.js` | The cards, the drawing tools, and how numbers and dates read |
| `player.js` | Steps through the cards |
| `export.js`, `zip.js` | Saving and sharing images |
| `saved.js` | Recaps kept in the browser on request |
| `_headers` | Security headers, for the local server and the future host |

The fonts are Londrina Solid and Schibsted Grotesk, under the SIL Open Font License (see `web/fonts`).

Design notes are in [docs](docs): [features](docs/feature-outline.md),
[metric definitions](docs/metrics.md), [recap data](docs/recap-data.md) and
[data sources](docs/playback-reporting-compatibility.md).
