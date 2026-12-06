"""Bounded OpenAI HTTP forwarding to one already-owned loopback engine."""
from collections import deque
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import select
import socket
import threading
import time
import uuid

HOST = "127.0.0.1"
BODY_LIMIT = 8 * 1024 * 1024
READ_SIZE = 64 * 1024
MODELS = "/v1/models"
CHAT = "/v1/chat/completions"


def client_base_url(session):
    """Use the broker advertised by the session, or its existing engine endpoint."""
    port = session.get("broker_port", session.get("port"))
    if type(port) is not int or not 0 < port < 65536:
        raise RuntimeError("The session has an invalid loopback inference port")
    return f"http://{HOST}:{port}/v1"


class _Server(ThreadingHTTPServer):
    allow_reuse_address = False

    def __init__(self, broker, port):
        self.broker = broker
        self.workers = threading.BoundedSemaphore(broker.queue_limit + 3)
        super().__init__((HOST, port), _Handler)

    def process_request(self, request, address):
        if not self.workers.acquire(blocking=False):
            try:
                request.settimeout(0.5)
                request.sendall(b"HTTP/1.1 503 Service Unavailable\r\nConnection: close\r\nContent-Length: 0\r\n\r\n")
            except OSError:
                pass
            finally:
                self.shutdown_request(request)
            return
        try:
            super().process_request(request, address)
        except BaseException:
            self.workers.release()
            raise

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.workers.release()

    def handle_error(self, request, address):
        # Handler failures must never print a request path, header or prompt.
        pass


def _disconnected(sock):
    try:
        readable, _, _ = select.select([sock], [], [], 0)
        return bool(readable) and sock.recv(1, socket.MSG_PEEK) == b""
    except OSError:
        return True


class _StreamEnd:
    """Recognise a complete OpenAI SSE terminal event without retaining payloads."""

    def __init__(self):
        self.done = False
        self._line = b""
        self._overflow = False
        self._data_lines = 0
        self._terminal_data = False

    def feed(self, chunk):
        # Keep only a small prefix of the current line. Long JSON deltas must not
        # be mistaken for a terminal event, even when they contain "[DONE]".
        for index, part in enumerate(chunk.split(b"\n")):
            if index:
                self._finish_line()
            if not self._overflow:
                if len(self._line) + len(part) > 32:
                    self._line = (self._line + part[:32])[:32]
                    self._overflow = True
                else:
                    self._line += part

    def _finish_line(self):
        line = self._line.removesuffix(b"\r")
        if not self._overflow and not line:
            if self._data_lines == 1 and self._terminal_data:
                self.done = True
            self._data_lines = 0
            self._terminal_data = False
        elif line.startswith(b"data:") or line == b"data":
            self._data_lines = min(2, self._data_lines + 1)
            value = line[5:] if line.startswith(b"data:") else b""
            self._terminal_data = not self._overflow and value.removeprefix(b" ") == b"[DONE]"
        self._line = b""
        self._overflow = False


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 5

    def log_message(self, format, *args):
        pass

    def _headers(self, status, request_id, content_type, length=None, encoding=None):
        self.close_connection = True
        self.send_response(status)
        self.send_header("Connection", "close")
        self.send_header("X-Request-Id", request_id)
        self.send_header("Content-Type", content_type)
        if length is not None:
            self.send_header("Content-Length", str(length))
        if encoding:
            self.send_header("Content-Encoding", encoding)
        self.end_headers()

    def _json(self, status, request_id, value):
        body = json.dumps(value).encode()
        self._headers(status, request_id, "application/json", len(body))
        self.wfile.write(body)

    def _error(self, status, request_id, message):
        self._json(status, request_id, {"error": {"message": message, "type": "broker_error"}})

    def _authorized_host(self):
        return (self.headers.get_all("Host") in ([HOST], [f"{HOST}:{self.server.server_port}"],
                                                 ["localhost"], [f"localhost:{self.server.server_port}"]))

    def do_GET(self):
        request_id = uuid.uuid4().hex
        if not self._authorized_host():
            self._error(400, request_id, "Loopback Host required")
        elif self.path in ("/health", "/running"):
            state = self.server.broker.snapshot()
            self._json(200 if state["ready"] else 503, request_id, state)
        elif self.path == MODELS:
            self._relay(request_id)
        else:
            self._error(404, request_id, "Unsupported broker endpoint")

    def do_POST(self):
        request_id = uuid.uuid4().hex
        if not self._authorized_host():
            self._error(400, request_id, "Loopback Host required")
            return
        if self.path != CHAT:
            self._error(404, request_id, "Unsupported broker endpoint")
            return
        lengths = self.headers.get_all("Content-Length", [])
        if (self.headers.get_all("Transfer-Encoding") or len(lengths) != 1
                or len(lengths[0]) > 10 or not lengths[0].isascii() or not lengths[0].isdecimal()):
            self._error(400, request_id, "Exactly one body length is required")
            return
        length = int(lengths[0])
        if length > BODY_LIMIT:
            self._error(413, request_id, "Request body exceeds the broker limit")
            return
        if self.headers.get_content_type() != "application/json":
            self._error(415, request_id, "Expected application/json")
            return
        body = self.rfile.read(length)
        if len(body) != length:
            self._error(400, request_id, "Incomplete request body")
            return
        self._relay(request_id, body)

    def _relay(self, request_id, body=None):
        broker = self.server.broker
        admitted, reason = broker._admit(request_id, self.connection)
        if not admitted:
            if reason is not None:
                self._error(503, request_id, reason)
            return
        try:
            broker._forward(self, request_id, body)
        finally:
            broker._release()


class Broker:
    """Loopback listener, FIFO admission and a single upstream slot."""

    def __init__(self, backend_port, *, port=0, queue_limit=8, queue_timeout=30, request_timeout=900):
        if type(backend_port) is not int or not 0 < backend_port < 65536 or backend_port == port:
            raise ValueError("Expected a separate, valid loopback upstream port")
        if type(queue_limit) is not int or not 0 <= queue_limit <= 32:
            raise ValueError("Queue limit must be an integer from zero to 32")
        if not (0 < queue_timeout <= 3600 and 0 < request_timeout <= 3600):
            raise ValueError("Timeouts must be between zero and one hour")
        self.backend_port = backend_port
        self.queue_limit = queue_limit
        self.queue_timeout = queue_timeout
        self.request_timeout = request_timeout
        self._condition = threading.Condition()
        self._queue = deque()
        self._active_since = None
        self._last_activity = None
        self._failed = False
        self._closed = False
        self._upstream = None
        self._thread = None
        self._server = _Server(self, port)
        self.port = self._server.server_port

    def __enter__(self):
        with self._condition:
            if self._closed or self._thread is not None:
                raise RuntimeError("A broker can only be started once")
            thread = threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.05},
                                      name="athena-inference-broker", daemon=True)
            try:
                thread.start()
            except RuntimeError:
                self._closed = True
                self._server.server_close()
                raise
            self._thread = thread
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        with self._condition:
            if self._closed:
                return
            self._closed = True
            self._condition.notify_all()
            if self._upstream is not None:
                try:
                    self._upstream.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
        if self._thread is not None:
            self._server.shutdown()
            self._thread.join()
        self._server.server_close()

    def snapshot(self):
        """Poll for readiness and request activity without reading any prompts."""
        with self._condition:
            now = time.monotonic()
            return {"ready": self._thread is not None and not (self._closed or self._failed),
                    "queued": len(self._queue),
                    "active": self._active_since is not None, "active_since_monotonic": self._active_since,
                    "last_activity_monotonic": self._last_activity, "heartbeat_monotonic": now}

    def _admit(self, request_id, client):
        deadline = time.monotonic() + self.queue_timeout
        with self._condition:
            if self._closed or self._failed:
                return False, "Broker upstream unavailable"
            if _disconnected(client):
                return False, None
            if self._active_since is None and not self._queue:
                self._active_since = self._last_activity = time.monotonic()
                return True, None
            if len(self._queue) >= self.queue_limit:
                return False, "Inference queue full"
            self._queue.append(request_id)
            try:
                while True:
                    if self._closed or self._failed:
                        return False, "Broker upstream unavailable"
                    if _disconnected(client):
                        return False, None
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        return False, "Inference queue timeout"
                    if self._active_since is None and self._queue[0] == request_id:
                        self._active_since = self._last_activity = time.monotonic()
                        return True, None
                    self._condition.wait(min(remaining, 0.05))
            finally:
                self._queue.remove(request_id)
                self._condition.notify_all()

    def _release(self):
        with self._condition:
            self._upstream = None
            self._active_since = None
            self._last_activity = time.monotonic()
            self._condition.notify_all()

    def _fail(self):
        with self._condition:
            self._failed = True
            self._condition.notify_all()

    def _forward(self, handler, request_id, body):
        conn = http.client.HTTPConnection(HOST, self.backend_port, timeout=min(5, self.request_timeout))
        started_response = False
        deadline = time.monotonic() + self.request_timeout
        try:
            conn.connect()
            with self._condition:
                if self._closed:
                    return
                self._upstream = conn.sock
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Upstream request deadline")
            conn.sock.settimeout(remaining)
            headers = {"X-Request-Id": request_id}
            if body is not None:
                headers["Content-Type"] = "application/json"
            conn.request(handler.command, handler.path, body, headers)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Upstream request deadline")
            conn.sock.settimeout(remaining)
            backend = conn.getresponse()
            with backend:
                if 300 <= backend.status < 400:
                    raise http.client.HTTPException("Upstream redirects are unsupported")
                started_response = True
                self._relay_response(handler, request_id, backend, deadline)
        except (OSError, http.client.HTTPException):
            # An interrupted upstream cannot prove inference has stopped. Retain the
            # admission barrier for this instance until the engine owner verifies cleanup.
            self._fail()
            if not started_response:
                try:
                    handler._error(502, request_id, "Local upstream failed")
                except OSError:
                    pass
        finally:
            conn.close()

    def _relay_response(self, handler, request_id, backend, deadline):
        connected = True
        content_type = backend.getheader("Content-Type", "").split(";", 1)[0].strip().lower()
        terminal = _StreamEnd() if 200 <= backend.status < 300 and content_type == "text/event-stream" else None
        try:
            handler._headers(backend.status, request_id, backend.getheader("Content-Type", "application/json"),
                             backend.length, backend.getheader("Content-Encoding"))
        except OSError:
            connected = False
        while True:
            if backend.isclosed() and backend.length in (None, 0):
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Upstream request deadline")
            self._upstream.settimeout(remaining)
            chunk = backend.read1(READ_SIZE)
            if not chunk:
                if backend.length not in (None, 0):
                    raise http.client.HTTPException("Incomplete upstream response")
                break
            if terminal is not None:
                terminal.feed(chunk)
            with self._condition:
                self._last_activity = time.monotonic()
            if connected:
                try:
                    handler.wfile.write(chunk)
                except OSError:
                    # Keep the slot while draining the same upstream response.
                    connected = False
        if terminal is not None and not terminal.done:
            # A clean HTTP EOF is not proof of completed OpenAI inference.
            # Fail closed before the slot is released, even if the client left.
            raise http.client.HTTPException("Incomplete upstream SSE stream")
