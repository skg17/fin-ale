"""A fake Jellyfin on a real local socket, serving the saved fixtures."""

import json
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
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                url = urlsplit(self.path)
                query = {k: v[0] for k, v in parse_qs(url.query).items()}
                auth = self.headers.get("Authorization")
                fake.requests.append((self.command, url.path, query, auth))
                if fake.slow:
                    fake.delay.wait(5)
                status, headers, body = fake.answer(url.path, query, auth)
                self.send_response(status)
                for item in headers.items():
                    self.send_header(*item)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        class Server(ThreadingHTTPServer):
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
