"""The scripts in tools: building the site, serving it, the example, and the sample capture."""

import hashlib
import importlib.util
import json
import subprocess
import sys
import threading
import urllib.error
import urllib.request
import zipfile
from functools import partial
from pathlib import Path

import pytest

from conftest import KEY, LOG, FakeJellyfin

ROOT = Path(__file__).parents[1]


def tool(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# Building

@pytest.fixture
def build(monkeypatch, tmp_path):
    """The real build, with a small file in place of the Pyodide download."""
    build = tool("build_site")
    for name in ("web", "src"):
        (tmp_path / name).symlink_to(ROOT / name)
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / "pyodide.mjs").write_bytes(b"pinned")
    monkeypatch.setattr(build, "ROOT", tmp_path)
    monkeypatch.setattr(build, "SITE", tmp_path / "dist" / "site")
    monkeypatch.setattr(build, "CACHE", cache)
    monkeypatch.setattr(build, "PYODIDE", {"pyodide.mjs": hashlib.sha256(b"pinned").hexdigest()})
    return build


def test_the_site_holds_everything_it_needs(build):
    build.main()
    made = {str(p.relative_to(build.SITE)) for p in build.SITE.rglob("*") if p.is_file()}
    assert {"index.html", "_headers", "fin_ale.zip", "pyodide/pyodide.mjs"} <= made
    assert "package.json" not in made


def test_the_python_in_the_site_runs_without_command_line_packages(build):
    build.main()
    bundle = build.SITE / "fin_ale.zip"
    with zipfile.ZipFile(bundle) as files:
        names = set(files.namelist())
    assert "fin_ale/browser.py" in names
    assert not names & {"fin_ale/cli.py", "fin_ale/app.py", "fin_ale/httpx_transport.py"}
    code = ("import sys; sys.modules.update(dict.fromkeys(['httpx', 'fastapi', 'ssl'])); "
            f"sys.path.insert(0, {str(bundle)!r}); import fin_ale.browser as b; print(b.__file__)")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert "fin_ale.zip" in done.stdout


def test_two_builds_are_identical(build):
    build.main()
    first = (build.SITE / "fin_ale.zip").read_bytes()
    build.main()
    assert (build.SITE / "fin_ale.zip").read_bytes() == first


def test_a_changed_download_is_refused(build):
    (build.CACHE / "pyodide.mjs").write_bytes(b"something else")
    with pytest.raises(SystemExit, match="not the file that was pinned"):
        build.main()
    assert not (build.CACHE / "pyodide.mjs").exists() and not build.SITE.exists()


# Serving

def test_the_local_server_sends_the_hosts_headers(tmp_path):
    serve = tool("serve_site")
    for name in ("index.html", "worker.js", "app.js"):
        (tmp_path / name).write_text("x")
    (tmp_path / "fonts").mkdir()
    serve.Handler.rules = serve.read_headers((ROOT / "web" / "_headers").read_text())
    server = serve.Server(("127.0.0.1", 0), partial(serve.Handler, directory=tmp_path))
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def headers(path):
        with opener.open(base + path) as answer:
            return answer.headers

    try:
        for path in ("/", "/index.html", "/?x=1"):
            policy = headers(path)["Content-Security-Policy"]
            assert "default-src 'none'" in policy and "wasm-unsafe-eval" not in policy
        assert headers("/worker.js")["Content-Security-Policy"].endswith("connect-src 'self'")
        script = headers("/app.js")
        assert script["Referrer-Policy"] == "no-referrer" and script["X-Content-Type-Options"] == "nosniff"
        assert script["Content-Type"] == "text/javascript"
        with pytest.raises(urllib.error.HTTPError, match="404"):
            headers("/fonts/")
    finally:
        server.shutdown()
        server.server_close()


# The example

def test_the_example_is_up_to_date(monkeypatch, tmp_path):
    """Fails when the calculations change: run tools/make_example.py and look at what moved."""
    example = tool("make_example")
    (tmp_path / "web").mkdir()
    monkeypatch.setattr(example, "ROOT", tmp_path)
    example.main()
    made = json.loads((tmp_path / "web" / "example.json").read_text())
    assert made == json.loads((ROOT / "web" / "example.json").read_text())


# Capturing samples from a real server

@pytest.fixture
def capture(jellyfin, monkeypatch, tmp_path):
    """Runs the script against the fake server, writing to a temporary folder."""
    capture = tool("capture_fixtures")
    monkeypatch.setattr(capture, "ACTIVITY", tmp_path / "activity")
    monkeypatch.setattr(capture, "FIXTURES", tmp_path / "reporting")
    monkeypatch.setattr(capture, "LOCAL", tmp_path / "local")
    monkeypatch.setattr(sys, "argv", ["capture_fixtures.py"])
    monkeypatch.setattr("builtins.input", lambda _: jellyfin.url)
    monkeypatch.setattr("getpass.getpass", lambda _: KEY)
    answers = {"/System/Info": jellyfin.info, "/System/Configuration": {}, "/Plugins": [],
               "/ScheduledTasks": []}
    for path, answer in answers.items():
        jellyfin.override[path] = (200, {}, json.dumps(answer).encode())
    return capture


def test_a_capture_holds_no_names_ids_dates_or_key(capture, jellyfin, tmp_path, capsys):
    private = {"names": ["Priya", "Secret Film", "Bedroom TV"], "id": "c0ffee" * 5 + "ab", "item": "beef" * 8}
    jellyfin.entries = [
        {"Id": n, "Type": "VideoPlayback" + "Stopped" * (n % 2),
         "Date": f"2026-05-0{1 + n // 2}T2{n % 2}:15:00Z",
         "UserId": private["id"], "ItemId": private["item"], "Severity": "Information",
         "Name": f"Priya {'has finished playing' if n % 2 else 'is playing'} Secret Film on Bedroom TV"}
        for n in range(6)]
    jellyfin.library[private["item"]] = {"Id": private["item"], "Type": "Movie", "Name": "Secret Film",
                                         "RunTimeTicks": 90 * 600_000_000}
    capture.main()
    written = {p.name: p.read_text() for p in tmp_path.rglob("*.json")}
    assert set(written) == {"entries.json", "findings.json"}
    everything = "".join(written.values()) + "".join(capsys.readouterr())
    for secret in [*private["names"], private["id"], private["item"], KEY, jellyfin.url, "Test Server"]:
        assert secret not in everything
    saved = json.loads(written["entries.json"])["Items"]
    assert len(saved) == 6 and saved[0]["Name"] == "User 1 is playing Item 1 on Device 1"
    assert not {e["Date"][:10] for e in saved} & {e["Date"][:10] for e in jellyfin.entries}
    assert {method for method, *_ in jellyfin.requests} == {"GET"}


def test_a_capture_keeps_the_samples_it_has(capture, tmp_path):
    capture.main()
    sample = tmp_path / "activity" / "entries.json"
    sample.write_text("kept")
    capture.main()
    assert sample.read_text() == "kept"


def test_a_capture_does_not_follow_redirects(capture, jellyfin):
    other = FakeJellyfin()
    try:
        jellyfin.override["/System/Info"] = (302, {"Location": other.url + LOG}, b"")
        with pytest.raises(SystemExit, match="HTTP 302"):
            capture.main()
        assert other.requests == []
    finally:
        other.close()


def test_only_reading_queries_are_allowed(capture):
    with pytest.raises(ValueError, match="read-only"):
        capture.Server("http://host", KEY).sql("DELETE FROM PlaybackActivity")
