"""Stand-in for the git cache and its clients, used by test-git-cache-kind.py.

serve  accepts health checks and Git discovery on the chart's configured ports.
probe  makes one request, and prints how it ended as JSON.
"""

import argparse
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import signal
import sys
import threading
from urllib.parse import urlsplit

COPIES = ("shallow", "full")
GIT_PREFIXES = tuple(f"/{copy_name}/" for copy_name in COPIES)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path not in self.server.paths:
            self.send_error(404)
            return
        if self.path.startswith(GIT_PREFIXES) and self.headers.get("Git-Protocol") != "version=2":
            self.send_error(400)
            return
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *args):
        pass


def listen(name, paths):
    host, port = os.environ[name].rsplit(":", 1)
    server = ThreadingHTTPServer((host, int(port)), Handler)
    server.paths = paths
    return server


def serve():
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    paths = {f"/{copy_name}/{host}/group/repo.git/info/refs?service=git-upload-pack"
             for host in os.environ["GIT_CACHE_ALLOWED_HOSTS"].split(",") for copy_name in COPIES}
    cache = listen("GIT_CACHE_LISTEN_ADDR", paths)
    threading.Thread(target=cache.serve_forever, daemon=True).start()
    listen("GIT_CACHE_HEALTH_ADDR", {"/health", "/ready", "/metrics"}).serve_forever()


def probe(url):
    """Returns how one request ended and which step it ended in."""
    parts = urlsplit(url)
    if parts.scheme != "http":
        raise ValueError(f"Expected an HTTP URL, got {url}")
    connection = HTTPConnection(parts.hostname, parts.port, timeout=2)
    step = "connect"
    try:
        connection.connect()
        step = "reply"
        headers = {"Git-Protocol": "version=2"} if parts.path.startswith(GIT_PREFIXES) else {}
        target = parts.path + ("?" + parts.query if parts.query else "")
        connection.request("GET", target, headers=headers)
        with connection.getresponse() as response:
            result = "ok" if response.status == 200 else f"HTTP {response.status}"
    except TimeoutError:
        result = "timeout"
    except OSError as err:
        result = f"{type(err).__name__}: {err}"
    finally:
        connection.close()
    return {"result": result, "step": step}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("serve")
    p = commands.add_parser("probe")
    p.add_argument("url")
    args = parser.parse_args()
    serve() if args.command == "serve" else print(json.dumps(probe(args.url)))
