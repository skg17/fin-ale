"""Serve dist/site on this computer, with the headers the real host will send.

    python3 tools/serve_site.py [port]

The headers come from web/_headers, in the format static hosts such as Cloudflare Pages read."""

import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SITE = Path(__file__).resolve().parents[1] / "dist" / "site"


def read_headers(text: str) -> dict[str, list[tuple[str, str]]]:
    rules: dict[str, list[tuple[str, str]]] = {}
    for line in text.splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        if not line[0].isspace():
            current = rules.setdefault(line.strip(), [])
        else:
            name, _, value = line.strip().partition(":")
            current.append((name, value.strip()))
    return rules


class Handler(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript",
                      ".mjs": "text/javascript", ".wasm": "application/wasm",
                      ".woff2": "font/woff2"}
    rules = {}

    def end_headers(self):
        path = self.path.split("?")[0]
        for pattern, headers in self.rules.items():
            if pattern == path or (pattern.endswith("*") and path.startswith(pattern[:-1])):
                for header in headers:
                    self.send_header(*header)
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def list_directory(self, path):
        self.send_error(404)

    def log_message(self, *args):
        pass


class Server(ThreadingHTTPServer):
    # A browser asks for everything at once. The default of 5 makes macOS turn some requests away.
    request_queue_size = 128


if __name__ == "__main__":
    if not (SITE / "index.html").exists():
        raise SystemExit("Run python3 tools/build_site.py first.")
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    Handler.rules = read_headers((SITE / "_headers").read_text())
    print(f"Fin-ale: http://localhost:{port}  (Ctrl+C to stop)")
    try:
        Server(("127.0.0.1", port), partial(Handler, directory=SITE)).serve_forever()
    except KeyboardInterrupt:
        pass
