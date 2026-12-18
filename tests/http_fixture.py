"""A local HTTP fixture server on 127.0.0.1 only, for the well-known probe tests (P10-A4).

Routes map a request path to (status, headers, body, delay seconds). Every request is recorded
with its method, path and headers, so tests can check what the probe sent, and what it did not.
"""

from __future__ import annotations

import contextlib
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

Route = tuple[int, dict[str, str], bytes, float]


@dataclass
class Fixture:
    port: int
    routes: dict[str, Route] = field(default_factory=dict)
    requests: list[tuple[str, str, dict[str, str]]] = field(default_factory=list)

    @property
    def origin(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def route(
        self, path: str, status: int = 200, body: bytes = b"", delay: float = 0.0, **headers: str
    ) -> None:
        self.routes[path] = (
            status,
            {k.replace("_", "-"): v for k, v in headers.items()},
            body,
            delay,
        )


@contextmanager
def fixture_server() -> Iterator[Fixture]:
    state = Fixture(port=0)

    class Handler(BaseHTTPRequestHandler):
        def _serve(self) -> None:
            state.requests.append((self.command, self.path, dict(self.headers.items())))
            status, headers, body, delay = state.routes.get(self.path, (404, {}, b"", 0.0))
            if delay:
                time.sleep(delay)
            self.send_response(status)
            for key, value in headers.items():
                self.send_header(key, value)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            with contextlib.suppress(BrokenPipeError, ConnectionResetError):
                self.wfile.write(body)

        do_GET = do_POST = do_HEAD = _serve

        def log_message(self, format: str, *args: object) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    state.port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield state
    finally:
        server.shutdown()
        server.server_close()
