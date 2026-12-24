"""A local HTTP file server for firmware images and uploads, built into the suite.

A firmware case hands the station a ``location`` URL and then waits for the station to report
that it downloaded the image. Until now that URL pointed at ``example.invalid``: the case could
check the statuses a station reports but never whether the station really fetched anything, and
an upload case had nowhere to send its file. This is the missing end of both: a server on
localhost that serves the image the case names, records the fetch the station made, and accepts
the uploads a case asks for.

It is deliberately small and local. It binds to loopback, it serves only what a test registered,
and it records every request so a case can assert on what arrived rather than on a status alone.
"""

from __future__ import annotations

import hashlib
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


@dataclass
class ServedFile:
    """One file this server hands out."""

    name: str
    content: bytes
    content_type: str = "application/octet-stream"

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.content).hexdigest()


@dataclass
class Upload:
    """One upload the server received, with what a case can assert on."""

    name: str
    method: str
    body: bytes
    headers: dict[str, str] = field(default_factory=dict)

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.body).hexdigest()

    @property
    def size(self) -> int:
        return len(self.body)


@dataclass
class Fetch:
    """One request the server answered, so a case can say the station really asked."""

    method: str
    path: str
    status: int
    bytes_sent: int = 0


class FileServer:
    """A loopback HTTP server that serves registered files and records what arrives.

    ``url(name)`` is the location a case hands the station; ``fetches`` and ``uploads`` are what
    the station did with it. Every path the server did not register answers 404, so a case that
    expects a fetch can tell "the station asked for the wrong path" from "the station never
    asked at all".
    """

    def __init__(self, host: str = "127.0.0.1", port: int = 0) -> None:
        self._files: dict[str, ServedFile] = {}
        self.fetches: list[Fetch] = []
        self.uploads: list[Upload] = []
        self._lock = threading.Lock()
        server = self

        class _Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_args) -> None:  # noqa: D401 - quiet: the record is below
                return

            def _not_found(self) -> None:
                # Recorded before the answer goes out: a client that has seen the 404 can rely
                # on the record being there, which is what a case asserts on. Recorded after,
                # the read raced the answer and CI saw an empty list on one interpreter.
                server._record(Fetch(self.command, self.path, 404))
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_GET(self) -> None:  # noqa: N802 - the name http.server calls
                name = self.path.lstrip("/").split("/")[-1]
                with server._lock:
                    served = server._files.get(name)
                if served is None:
                    self._not_found()
                    return
                server._record(Fetch("GET", self.path, 200, len(served.content)))
                self.send_response(200)
                self.send_header("Content-Type", served.content_type)
                self.send_header("Content-Length", str(len(served.content)))
                self.send_header("ETag", f'"{served.sha256}"')
                self.end_headers()
                self.wfile.write(served.content)

            def _receive(self) -> None:
                name = self.path.lstrip("/").split("/")[-1]
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else b""
                with server._lock:
                    server.uploads.append(
                        Upload(
                            name=name,
                            method=self.command,
                            body=body,
                            headers={key.lower(): value for key, value in self.headers.items()},
                        )
                    )
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()
                server._record(Fetch(self.command, self.path, 200))

            do_PUT = _receive  # noqa: N815 - the name http.server calls
            do_POST = _receive  # noqa: N815 - the name http.server calls

        self._server = ThreadingHTTPServer((host, port), _Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    # ----------------------------------------------------------------- the surface a case uses
    def add(self, name: str, content: bytes, content_type: str = "application/octet-stream") -> str:
        """Register a file and return the URL a case hands the station."""
        with self._lock:
            self._files[name] = ServedFile(name=name, content=content, content_type=content_type)
        return self.url(name)

    def url(self, name: str) -> str:
        """The URL of a registered file, or of the upload path a case asks the station for."""
        return f"{self.base}/files/{name}"

    def upload_url(self, name: str) -> str:
        """The URL a station uploads to; whatever arrives is in ``uploads``."""
        return f"{self.base}/upload/{name}"

    @property
    def base(self) -> str:
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}"

    def fetches_of(self, name: str) -> list[Fetch]:
        return [fetch for fetch in self.fetches if fetch.path.endswith(name)]

    def uploads_of(self, name: str) -> list[Upload]:
        return [upload for upload in self.uploads if upload.name == name]

    # --------------------------------------------------------------------- lifecycle
    def start(self) -> "FileServer":
        self._thread.start()
        return self

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    def __enter__(self) -> "FileServer":
        return self.start()

    def __exit__(self, *_exc_info: Any) -> None:
        self.stop()

    def _record(self, fetch: Fetch) -> None:
        with self._lock:
            self.fetches.append(fetch)
