"""A fake Jellyfin on a real local socket, serving the saved fixtures."""

import json
import os
import re
import socket
import ssl
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
import trustme

FIXTURES = Path(__file__).parent / "fixtures"
KEY = "testkey0123456789"
LOG = "/System/ActivityLog/Entries"
MINUTE = 600_000_000  # Jellyfin's ticks
PICTURE = bytes.fromhex(  # a 1x1 PNG
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c63"
    "f85f10f41f0006f402c1fb6a17a60000000049454e44ae426082")


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """No test may leave this computer, or pick up a real server from the developer's settings."""
    for name in [n for n in os.environ if n.startswith("FIN_ALE_") and n != "FIN_ALE_BROWSER"]:
        monkeypatch.delenv(name)
    for method in ("connect", "connect_ex"):
        real = getattr(socket.socket, method)

        def guarded(sock, address, real=real):
            if sock.family in (socket.AF_INET, socket.AF_INET6) and address[0] not in (
                    "127.0.0.1", "::1", "localhost"):
                raise AssertionError(f"a test tried to reach {address[0]}")
            return real(sock, address)

        monkeypatch.setattr(socket.socket, method, guarded)


def load(name):
    return json.loads((FIXTURES / name).read_text())


class FakeJellyfin:
    def __init__(self, certificate=None):
        self.info = load("system/info_public.json")
        self.entries = load("activity_log/entries.json")["Items"]
        self.users = [{"Id": e["UserId"], "Name": e["Name"].split(" is ")[0]} for e in self.entries
                      if " is playing" in e["Name"]]
        self.users = list({u["Id"]: u for u in self.users}.values())
        self.library = {}  # id: item, as /Items returns it
        self.legacy = False  # before 12.0: no type, maxDate or sorting
        self.override = {}  # path: (status, headers, body)
        self.delay = threading.Event()
        self.slow = False
        self.requests = []  # (method, path, query, Authorization header)
        self.headers = []  # every header of those requests
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                url = urlsplit(self.path)
                query = {k: v[0] for k, v in parse_qs(url.query).items()}
                auth = self.headers.get("Authorization")
                fake.requests.append((self.command, url.path, query, auth))
                fake.headers.append(dict(self.headers.items()))
                if fake.slow:
                    fake.delay.wait(5)
                status, headers, body = fake.answer(url.path, query, auth)
                self.send_response(status)
                for item in headers.items():
                    self.send_header(*item)
                self.send_header("Access-Control-Allow-Origin", "*")  # Jellyfin's default
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_OPTIONS(self):  # a browser asks first, because of the Authorization header
                self.send_response(204)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Headers", "authorization")
                self.end_headers()

            def log_message(self, *args):
                pass

        class Server(ThreadingHTTPServer):
            request_queue_size = 128

            def handle_error(self, *args):  # expected when a client gives up
                pass

        self.server = Server(("127.0.0.1", 0), Handler)
        if certificate:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            certificate.configure_cert(context)
            self.server.socket = context.wrap_socket(self.server.socket, server_side=True)
        scheme = "https" if certificate else "http"
        self.url = f"{scheme}://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()

    def answer(self, path, query, auth):
        if path in self.override:
            return self.override[path]
        if path == "/System/Info/Public":
            return 200, {}, json.dumps(self.info).encode()
        if re.fullmatch("/Items/[0-9a-f]{32}/Images/Primary", path):  # needs no key
            return 200, {"Content-Type": "image/png"}, PICTURE
        if path not in (LOG, "/Users", "/Items"):
            return 404, {}, b""
        if auth != f'MediaBrowser Token="{KEY}"':
            return 401, {}, b""
        answer = {LOG: self.log_page, "/Items": self.items_page, "/Users": lambda _: self.users}[path]
        return 200, {}, json.dumps(answer(query)).encode()

    def items_page(self, query):
        if "ids" in query:
            found = [self.library[i] for i in query["ids"].split(",") if i in self.library]
            # The real server ignores an empty filter and lists its top folders.
            found = found or [{"Id": "f" * 32, "Type": "CollectionFolder", "Name": "Movies"}]
            return {"Items": found, "TotalRecordCount": len(found)}
        kinds = query["includeItemTypes"].split(",")
        items = [i for i in self.library.values() if i["Type"] in kinds]
        start = int(query["startIndex"])
        return {"Items": items[start:start + int(query["limit"])], "TotalRecordCount": len(items)}

    def log_page(self, query):
        def when(text):
            parsed = datetime.fromisoformat(text)
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)

        items = [e for e in self.entries
                 if "minDate" not in query or when(e["Date"]) >= when(query["minDate"])]
        descending = True
        if not self.legacy:
            items = [e for e in items
                     if query.get("type", "") in e["Type"]
                     and ("maxDate" not in query or when(e["Date"]) <= when(query["maxDate"]))]
            descending = query.get("sortOrder") != "Ascending"
        items.sort(key=lambda e: e["Date"], reverse=descending)
        start = int(query.get("startIndex", 0))
        return {"Items": items[start:start + int(query.get("limit", 100))],
                "TotalRecordCount": len(items), "StartIndex": start}

    def stock_library(self):
        """Put every item in the log in the library, as 90 minute dramas."""
        for e in self.entries:
            self.library[e["ItemId"]] = {
                "Id": e["ItemId"], "Type": "Movie", "Name": "Film " + e["ItemId"][:4],
                "RunTimeTicks": 90 * MINUTE, "Genres": ["Drama"]}

    def close(self):
        self.delay.set()
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def jellyfin():
    fake = FakeJellyfin()
    yield fake
    fake.close()


@pytest.fixture
def authority():
    return trustme.CA()


@pytest.fixture
def secure_jellyfin(authority):
    fake = FakeJellyfin(authority.issue_cert("127.0.0.1"))
    yield fake
    fake.close()
