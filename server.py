"""Loopback-only Research Board UI."""
import html
import json
import tempfile
import mimetypes
import secrets
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import store
from workflows import action, state

STATIC = Path(__file__).parent / "board"
FILES = {"/": "index.html", "/app.js": "app.js", "/styles.css": "styles.css"}


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, handler):
        super().__init__(address, handler)
        self.slots = threading.BoundedSemaphore(24)

    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        request.settimeout(10)
        super().process_request(request, address)

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.slots.release()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def reply(self, code, body, mime="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' https://i.ytimg.com https://yt3.googleusercontent.com https://yt3.ggpht.com; frame-src https://www.youtube-nocookie.com; frame-ancestors 'none'; form-action 'self'; base-uri 'none'",
        )
        self.end_headers()
        self.wfile.write(data)

    def valid_host(self):
        return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

    def authorized(self):
        supplied = self.headers.get("X-Board-Token", "")
        return supplied.isascii() and secrets.compare_digest(
            supplied, self.server.token
        )

    def do_GET(self):
        if not self.valid_host():
            return self.reply(403, {})
        if self.path == "/api/state":
            if not self.authorized():
                return self.reply(403, {})
            start = getattr(self.server, "start_page", None)
            if start:
                start.unlink(missing_ok=True)
            return self.reply(200, state())
        if self.path not in FILES:
            return self.reply(404, {})
        path = STATIC / FILES[self.path]
        if STATIC.is_symlink() or path.is_symlink() or not path.is_file():
            return self.reply(404, {})
        self.reply(
            200,
            path.read_bytes(),
            mimetypes.guess_type(path.name)[0] + "; charset=utf-8",
        )

    def do_POST(self):
        if (
            not self.valid_host()
            or self.headers.get("Origin") != "http://" + self.headers.get("Host", "")
            or not self.authorized()
        ):
            return self.reply(403, {"error": "Reload the local board."})
        if (
            self.path != "/api/action"
            or self.headers.get_content_type() != "application/json"
        ):
            return self.reply(404, {})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 16000:
                raise ValueError("Invalid request size.")
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict) or not isinstance(
                data.get("params", {}), dict
            ):
                raise ValueError("Invalid request.")
            result = action(data.get("name", ""), data.get("params", {}))
            self.reply(200, {"result": result})
        except (ValueError, OSError, TypeError) as err:
            self.reply(400, {"error": str(err)})
        except Exception:
            self.reply(
                500, {"error": "The local board could not complete that action."}
            )


def serve(port=0, launch=True, setup=False, browser_file=False):
    with tempfile.TemporaryDirectory(prefix="research-board-") as private, LocalServer(
        ("127.0.0.1", port), Handler
    ) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        with store.connect() as db:
            store.put(db, "config", "board_url", url)
        server.token = secrets.token_urlsafe(32)
        entry = url + "#access=" + server.token
        if setup and state()["status"]["connection"] == "missing":
            entry += "&page=settings"
        if launch or browser_file:
            # The launcher can expose its arguments in the system process list.
            # Give it only a filename inside the owner's private temporary directory.
            start = Path(private) / "open.html"
            start.write_text(
                '<meta name="referrer" content="no-referrer">'
                '<meta http-equiv="refresh" content="0;url=' + html.escape(entry, quote=True) + '">',
                encoding="utf-8",
            )
            start.chmod(0o600)
            server.start_page = start
            if browser_file:
                print(start.as_uri(), flush=True)
            else:
                print(url, flush=True)
                def open_browser():
                    if not webbrowser.open(start.as_uri()):
                        print("Open this file in a browser:", start, flush=True)
                threading.Timer(0.25, open_browser).start()
        else:
            print(entry, flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
