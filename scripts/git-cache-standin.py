"""Stand-in for the git cache and its clients, used by test-git-cache-kind.py.

serve  accepts health checks and Git discovery on the chart's configured ports.
probe  makes one request, and prints how it ended as JSON.
"""

import argparse
from http.client import HTTPResponse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import signal
import socket
import ssl
import sys
import threading
from urllib.parse import urlsplit


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path not in self.server.paths:
            self.send_error(404)
            return
        if isinstance(self.connection, ssl.SSLSocket) and self.headers.get("Git-Protocol") != "version=2":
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
    paths = {f"/v2/{folder}/{host}/group/repo.git/info/refs?service=git-upload-pack"
             for host in os.environ["GIT_CACHE_ALLOWED_HOSTS"].split(",") for folder in ("requested", "full")}
    https = listen("GIT_CACHE_LISTEN_ADDR", paths)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(os.environ["GIT_CACHE_TLS_CERT_PATH"], os.environ["GIT_CACHE_TLS_KEY_PATH"])
    https.socket = context.wrap_socket(https.socket, server_side=True, do_handshake_on_connect=False)
    threading.Thread(target=https.serve_forever, daemon=True).start()
    listen("GIT_CACHE_HEALTH_ADDR", {"/health", "/ready", "/metrics"}).serve_forever()


def probe(url, ca):
    """Returns how one request ended and which step it ended in."""
    parts = urlsplit(url)
    port = parts.port or (443 if parts.scheme == "https" else 80)
    step = "connect"
    try:
        sock = socket.create_connection((parts.hostname, port), timeout=2)
        step = "reply"
        headers = f"Host: {parts.netloc}\r\n"
        if parts.scheme == "https":
            sock = ssl.create_default_context(cafile=ca).wrap_socket(sock, server_hostname=parts.hostname)
            headers += "Git-Protocol: version=2\r\n"
        target = parts.path + ("?" + parts.query if parts.query else "")
        with sock, HTTPResponse(sock) as response:
            sock.sendall(f"GET {target} HTTP/1.0\r\n{headers}\r\n".encode())
            response.begin()
            result = "ok" if response.status == 200 else f"HTTP {response.status}"
    except TimeoutError:
        result = "timeout"
    except OSError as err:
        result = f"{type(err).__name__}: {err}"
    return {"result": result, "step": step}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("serve")
    p = commands.add_parser("probe")
    p.add_argument("url")
    p.add_argument("--ca")
    args = parser.parse_args()
    serve() if args.command == "serve" else print(json.dumps(probe(args.url, args.ca)))
