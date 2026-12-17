"""The built site in a real browser, against the fake Jellyfin.

    python3 tools/build_site.py && pytest -m browser

Uses the Google Chrome that is installed. Set FIN_ALE_BROWSER to another Playwright channel, such as
msedge, or to chromium after "playwright install chromium". Left out of a plain pytest run."""

import importlib.util
import io
import json
import os
import re
import struct
import threading
import zipfile
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from conftest import KEY
from test_browser import Page

pytestmark = pytest.mark.browser
ROOT = Path(__file__).parents[2]
SITE = ROOT / "dist" / "site"


@pytest.fixture(scope="module")
def site():
    """dist/site on a free port, sent by the real local server with its security headers."""
    if not (SITE / "fin_ale.zip").exists():
        pytest.fail("Run python3 tools/build_site.py first.")
    spec = importlib.util.spec_from_file_location("serve_site", ROOT / "tools" / "serve_site.py")
    serve = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(serve)
    serve.Handler.rules = serve.read_headers((SITE / "_headers").read_text())
    serve.Server.handle_error = lambda *_: None  # expected when a test leaves during a download
    server = serve.Server(("127.0.0.1", 0), partial(serve.Handler, directory=SITE))
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


@pytest.fixture(scope="module")
def chrome():
    from playwright.sync_api import sync_playwright  # only these tests need it
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            channel=os.environ.get("FIN_ALE_BROWSER", "chrome"),
            args=["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])  # no internet
        yield browser
        browser.close()


@pytest.fixture
def tab(chrome, site):
    """A fresh visit. Fails the test if the page logs an error, breaks its own security policy,
    or contacts anything but this site and the fake server."""
    context = chrome.new_context(reduced_motion="reduce", accept_downloads=True)
    context.set_default_timeout(20_000)
    tab = context.new_page()
    tab.problems, tab.hosts = [], set()
    tab.on("pageerror", lambda err: tab.problems.append(str(err)))
    tab.on("console", lambda m: tab.problems.append(m.text))
    tab.on("request", lambda r: tab.hosts.add(urlsplit(r.url).hostname or urlsplit(r.url).scheme))
    tab.goto(site)
    yield tab
    context.close()
    assert tab.problems == []
    assert tab.hosts <= {"127.0.0.1", "blob"}


def connect(tab, url, key=KEY):
    if tab.locator("#welcome").is_visible():
        tab.click("#begin")
        tab.click("#explained")
    tab.fill("#url", url)
    tab.fill("#key", key)
    tab.click("#connect-button")


def make_recap(tab, person="User 1", zone="America/New_York"):
    tab.get_by_role("radio", name="2026").check()
    tab.get_by_role("radio", name=person, exact=True).check()
    tab.select_option("#zone", zone)
    tab.click("#make")


def stored(tab):
    """Everything this site has kept in the browser."""
    return tab.evaluate("""async () => ({ local: { ...localStorage }, session: { ...sessionStorage },
        cookies: document.cookie, databases: await indexedDB.databases(), caches: await caches.keys(),
        workers: (await navigator.serviceWorker.getRegistrations()).length })""")


NOTHING = {"local": {}, "session": {}, "cookies": "", "databases": [], "caches": [], "workers": 0}


def expected_recap(url, person, zone):
    """The same visit in ordinary Python. In a thread, because Playwright's loop is running here."""
    def visit():
        page = Page()
        users = page.call("connect", url=url, key=KEY)["ok"]["users"]
        page.call("load", year=2026, zone=zone)
        return page.call("recap", user=next(u["id"] for u in users if u["name"] == person))["ok"]
    with ThreadPoolExecutor(1) as pool:
        return pool.submit(visit).result()


def test_a_whole_visit(tab, jellyfin):
    jellyfin.stock_library()
    connect(tab, jellyfin.url)
    tab.wait_for_selector("#choose:visible")
    assert tab.input_value("#key") == ""  # gone from the page once it has been used
    make_recap(tab)
    tab.wait_for_selector("#recap:visible")
    assert "User 1's year on Jellyfin: 2026" in tab.text_content("#card-text")
    assert stored(tab) == NOTHING

    sent = list(jellyfin.requests)
    assert sent[0][1:] == ("/System/Info/Public", {}, None)
    assert {method for method, *_ in sent} == {"GET"}
    assert all(KEY not in str([path, query]) for _, path, query, _ in sent)
    pictures = [auth for _, path, _, auth in sent if path.endswith("/Primary")]
    assert pictures and set(pictures) == {None}
    assert not any({"cookie", "referer"} & {name.lower() for name in headers} for headers in jellyfin.headers)

    tab.click("#leave")
    tab.click("#keep")
    kept = stored(tab)
    assert {**kept, "local": {}} == NOTHING and list(kept["local"]) == ["fin-ale.recaps"]
    assert KEY not in json.dumps(kept) and jellyfin.url not in json.dumps(kept)
    entry, = json.loads(kept["local"]["fin-ale.recaps"])
    assert entry["recap"] == expected_recap(jellyfin.url, "User 1", "America/New_York")


def test_the_worker_cannot_reach_other_servers(tab, jellyfin):
    """The worker holds the key and the history, so the browser must refuse it."""
    connect(tab, jellyfin.url)
    tab.wait_for_selector("#choose:visible")
    before = len(jellyfin.requests)
    attempt = "url => fetch(url).then(() => 'reached', (err) => err.name)"
    address = jellyfin.url + "/System/Info/Public"
    assert tab.workers[0].evaluate(attempt, address) == "TypeError"
    assert len(jellyfin.requests) == before
    assert tab.evaluate(attempt, address) == "reached"  # so it was the policy that stopped the worker


def test_failures_explain_themselves_and_can_be_retried(tab, jellyfin):
    connect(tab, jellyfin.url, "wrong")
    tab.locator("#connect-error", has_text="didn't accept this API key").wait_for()
    tab.fill("#url", "jellyfin")
    tab.click("#connect-button")
    tab.locator("#connect-error", has_text="Enter the whole address").wait_for()
    connect(tab, "http://127.0.0.1:1")
    tab.locator("#connect-error", has_text="couldn't get an answer").wait_for()
    assert jellyfin.url not in "".join(tab.problems)
    tab.problems.clear()  # Chrome reports the refused requests itself
    connect(tab, jellyfin.url)
    tab.wait_for_selector("#choose:visible")
    assert stored(tab) == NOTHING


def test_text_from_the_server_stays_text(tab, jellyfin):
    nasty = "<img src=x onerror=document.title='broken'><b>Ann</b>"
    jellyfin.info["ServerName"] = nasty
    jellyfin.users[0]["Name"] = nasty
    jellyfin.stock_library()
    for item in jellyfin.library.values():
        item["Name"] = nasty
    connect(tab, jellyfin.url)
    tab.wait_for_selector("#choose:visible")
    assert nasty in tab.text_content("#server-line")
    make_recap(tab, nasty)
    tab.wait_for_selector("#recap:visible")
    assert nasty in tab.text_content("#card-text")
    tab.click("#overview-button")
    assert tab.locator("main b, main img, #recap b, #recap img").count() == 0
    assert tab.title().startswith("Fin-ale")


def test_cancelling_a_slow_server(tab, jellyfin):
    connect(tab, jellyfin.url)
    tab.wait_for_selector("#choose:visible")
    jellyfin.slow = True
    make_recap(tab)
    tab.wait_for_selector("#progress:visible")
    tab.click("#cancel")
    tab.wait_for_selector("#choose:visible")
    jellyfin.slow = False
    jellyfin.delay.set()
    tab.click("#make")
    tab.wait_for_selector("#recap:visible")


def test_clear_data_forgets_everything(tab, jellyfin):
    connect(tab, jellyfin.url)
    tab.wait_for_selector("#choose:visible")
    make_recap(tab)
    tab.wait_for_selector("#recap:visible")
    tab.click("#leave")
    tab.click("#keep")
    tab.locator("#kept", has_text="Saved").wait_for()
    tab.click("header [data-open=clear]")
    tab.click("#clear-now")
    tab.wait_for_selector("#welcome:visible")
    assert stored(tab) == NOTHING and tab.workers == []
    page = tab.content()
    assert [text for text in ("User 1", "Test Server", jellyfin.url) if text in page] == []
    tab.go_back()
    tab.wait_for_selector("#welcome:visible")


def test_a_saved_recap_returns_and_can_be_deleted(tab, site):
    recap = json.loads((ROOT / "web" / "example.json").read_text())
    entry = [{"made": "2026-01-02T00:00:00Z", "recap": recap}]
    tab.evaluate("text => localStorage.setItem('fin-ale.recaps', text)", json.dumps(entry))
    tab.reload()
    assert "Sam, 2025" in tab.text_content("#saved-list")
    tab.get_by_role("button", name="Open Sam, 2025").click()
    tab.wait_for_selector("#recap:visible")
    tab.click("#leave")
    tab.get_by_role("button", name="Delete Sam, 2025").click()
    assert tab.locator("#saved").is_hidden()
    assert json.loads(stored(tab)["local"]["fin-ale.recaps"]) == []


def open_example(tab):
    tab.click("#example")
    tab.wait_for_selector("#recap:visible")


def test_moving_through_the_cards(tab):
    open_example(tab)
    card = tab.locator("#card")
    assert card.get_attribute("aria-label") == "Opening title" and tab.locator("#previous").is_disabled()
    tab.keyboard.press("ArrowRight")
    assert card.get_attribute("aria-label") == "Total watch time"
    tab.keyboard.press("ArrowLeft")
    assert card.get_attribute("aria-label") == "Opening title"
    tab.click("#overview-button")
    assert tab.locator("#overview button").count() == 11
    tab.locator("#overview button").last.click()
    assert tab.locator("#next").get_attribute("aria-label") == "Finish"
    tab.click("#next")
    tab.wait_for_selector("#welcome:visible")


def picture_size(png):
    assert png[:8] == b"\x89PNG\r\n\x1a\n" and len(png) > 20_000  # a blank card is far smaller
    return struct.unpack(">II", png[16:24])


def test_saving_images(tab):
    open_example(tab)
    tab.click("#export-button")
    assert not tab.is_checked("#export-name")  # names and other people are left out unless asked for
    assert not tab.is_checked("#export-cards [value=household]")
    for shape, size in (("story", (1080, 1920)), ("square", (1080, 1080))):
        tab.check(f"#export [value={shape}]")
        with tab.expect_download() as download:
            tab.click("#save-images")
        assert download.value.suggested_filename == "fin-ale-2025.zip"
        files = zipfile.ZipFile(io.BytesIO(Path(download.value.path()).read_bytes()))
        assert files.testzip() is None
        assert len(files.namelist()) == 10 and files.namelist()[0] == "fin-ale-2025-01-intro.png"
        assert not any("household" in name for name in files.namelist())
        assert {picture_size(files.read(name)) for name in files.namelist()} == {size}
    for box in tab.locator("#export-cards input").all()[1:]:
        box.uncheck()
    with tab.expect_download() as download:
        tab.click("#save-images")
    assert download.value.suggested_filename == "fin-ale-2025-01-intro.png"
    assert picture_size(Path(download.value.path()).read_bytes()) == (1080, 1080)


@pytest.mark.parametrize("width", [360, 768])
def test_nothing_spills_off_a_small_screen(tab, width):
    tab.set_viewport_size({"width": width, "height": 780})

    def fits():
        return tab.evaluate("document.documentElement.scrollWidth <= innerWidth")

    assert fits()
    tab.click("#begin")
    assert fits()
    tab.click("#explained")
    tab.fill("#url", "http://192.168.1.20:8096")
    assert fits()
    tab.click("a.mark")
    open_example(tab)
    assert fits() and re.search("2025", tab.text_content("#card-text"))
