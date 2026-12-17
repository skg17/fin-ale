# Tests

Four layers. None needs a Jellyfin server, an API key or any of your settings: they use a fake Jellyfin on
this computer ([conftest.py](../tests/conftest.py)) and the saved, anonymised sample.

| Layer | Command | Tests | Time | Needs |
| --- | --- | --- | --- | --- |
| 1. Python | `pytest` | 328 | 3 s | Python 3.11+, `.[dev]` |
| 2. Site code | `node --test "tests/web/*.test.js"` | 40 | 0.4 s | Node, `python3`. No npm packages |
| 3. Calculations in the site's Python | `pytest -m pyodide` | 1, which runs 195 | 4 s | Layer 1, Node, the built site |
| 4. The site in a browser | `pytest -m browser` | 11 | 17 s | Layer 1, `.[browser]`, Google Chrome, the built site |

Linting is separate: `pylint src tools tests`. See [Linting](#linting).

Times are from the Mac they were written on. A plain `pytest` leaves out layers 3 and 4. Asking for one of
them without what it needs is a failure, not a skip, so CI can't pass by accident.

## Run them

From the project folder, once:

```bash
python3 -m venv .venv
.venv/bin/pip install '.[dev,browser]'
python3 tools/build_site.py
```

Then:

```bash
.venv/bin/pytest
node --test "tests/web/*.test.js"
.venv/bin/pytest -m pyodide
.venv/bin/pytest -m browser
```

Build the site again after changing `web` or `src`, because layers 3 and 4 test what was built.
The first build is the only step that needs the internet besides installing packages.

## What each group covers

### 1. Python

| File | Tests | Covers |
| --- | --- | --- |
| `test_client.py` | 60 | Addresses and keys that are refused, server check before the key is sent, versions, every error status, timeouts, certificates, proxies, redirects, cookies, and the key staying out of logs and errors |
| `test_activity_log.py` | 24 | Paging, old and new servers, entries added while reading, damaged answers, and where a year starts and ends in six time zones |
| `test_library_source.py` | 8 | People, batches, progress, unknown ids, failures |
| `test_plays.py` | 48 | The counting rules in [metrics.md](metrics.md), clock changes, and matching deleted or re-added items |
| `test_recap.py` | 27 | Year edges, leap day, coverage, rankings, genres, comparisons, hidden fields, and that every field is documented |
| `test_consistency.py` | 120 | 60 random histories, each checked two ways: the figures agree with each other, and with the separate code in `tools/capture_fixtures.py`. The seeds are fixed, so it can't be flaky |
| `test_browser.py` | 14 | What the website calls: a whole visit, last year's comparison, errors, and no key in any answer or log |
| `test_cli.py` | 17 | The three commands, prompts, settings, cancelling, and that nothing is saved |
| `test_tools.py` | 10 | The site build and its pinned hashes, the local server's security headers, whether `example.json` is up to date, and that captured samples hold no names, ids or key |

Every test blocks connections to other computers and ignores `FIN_ALE_*` settings.

### 2. Site code

| File | Tests | Covers |
| --- | --- | --- |
| `address.test.js` | 5 | Private, public and disguised addresses, and the advice for each browser |
| `jellyfin.test.js` | 8 | Request options, redirects, the size limit, cancelling, home network retries, artwork without the key |
| `python.test.js` | 5 | Messages to and from the worker, and what happens if Python can't load |
| `saved.test.js` | 4 | Saving, deleting, damaged data, browsers that refuse |
| `output.test.js` | 7 | Zip files, numbers, dates, which cards are shown, names |
| `drawing.test.js` | 5 | Every card at both sizes with normal, missing and awkward data |
| `site.test.js` | 6 | Nothing loads from elsewhere, only `saved.js` stores anything, nothing is logged, and the security policy |

### 3. Calculations in the site's Python

Runs `test_plays.py`, `test_recap.py` and `test_consistency.py` inside Pyodide, on the `fin_ale.zip` that the
site ships. Visitors get Python 3.14 and pydantic 2.12.5 from there, not the versions installed for layer 1.

### 4. The site in a browser

[test_site.py](../tests/browser/test_site.py) opens the built site with its real security headers. It checks:

- A whole visit gives the same recap as ordinary Python. The key goes only to the server, and nothing is stored
  until "Save in this browser" is pressed.
- The worker that holds the key can't reach any other server.
- Failed connections, cancelling, saved recaps, "Clear data", moving through the cards, saving images at both
  sizes, HTML in names and titles, and small screens.

It uses the installed Google Chrome, offline. For another browser, set `FIN_ALE_BROWSER` to a Playwright
channel such as `msedge`, or to `chromium` after `playwright install chromium`.

## Linting

```bash
.venv/bin/pylint src tools tests
```

Pylint comes with `.[dev]` and takes about 5 seconds. Any message at all fails the command. The settings are in
[pyproject.toml](../pyproject.toml). Turned off, each for the whole project: missing docstrings, size limits such
as "too many locals", and four style rules that clash with how the code or pytest works. The JavaScript isn't
linted, because pylint only reads Python.

## For CI

| Job | Runs on | Steps |
| --- | --- | --- |
| `lint` | Python 3.14 | `pip install '.[dev]'`, `pylint src tools tests` |
| `python` | Python 3.11, 3.12, 3.13 and 3.14 | `pip install '.[dev]'`, `pytest` |
| `web` | Node, any `python3` | `node --test "tests/web/*.test.js"` |
| `site` | Python 3.14, Node, Chrome | `pip install '.[dev,browser]'`, `python tools/build_site.py`, `pytest -m pyodide`, `pytest -m browser` |

- **Jobs:** they don't depend on each other, so they can run side by side.
- **Versions used here:** Python 3.11 to 3.14, Node 25.2, pytest 9.2, pylint 4.2, Playwright 1.66. Node must be 21 or
  later, because the command uses a pattern. Other Node versions haven't been tried.
- **Browser:** GitHub's Ubuntu machines come with Google Chrome, so no browser install should be needed. If yours
  doesn't, run `playwright install --with-deps chromium` and set `FIN_ALE_BROWSER=chromium`.
- **Cache:** keep `.local/pyodide-314.0.8` (15 MB), keyed on the hash of `tools/build_site.py`. Without it, every
  run downloads Pyodide. The build checks every file against its pinned hash either way.
- **Secrets:** none. `permissions: contents: read` is enough.
- **Package versions aren't locked**, so a new release of a dependency can break a run without any change here.
  Pylint is the likeliest, because new versions add checks. Pin it (`pylint==4.2.0`) if that gets annoying.

## Not covered

- **Linux.** Everything here has only run on a Mac. The first CI run is the first try on Linux.
- **Safari and Firefox.** Layer 4 is Chrome only. The rules about what those browsers block come from tests by hand.
- **The browser's local network question**, which needs the site on a real `https://` address.
- **How the cards look.** Tests check that they draw, not that they look right.
- **Sharing and copying images.** Saving is tested. The share sheet belongs to the system.
- **A real Jellyfin server.** The fake copies 12.4 and the paging of versions before 12.0.
- **Playback Reporting** in `tools/capture_fixtures.py`, because the plugin was never available to check against.
- **Accessibility checks** by a tool, and loading speed.
- **"Clear data" and memory.** The test checks the page, storage and worker. Parts of the last recap can stay in
  the tab's memory until it is closed or reloaded.

There were no failures in eight repeat runs of layers 1 and 2, or three of layer 4. `test_timeout` waits 0.2
seconds on purpose. Nothing else in layer 1 takes longer.
