"""Offline HTTP and SSE compatibility checks against a loopback stub."""
import contextlib
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import socket
import statistics
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hermeslab.broker import Broker, CHAT, HOST, MODELS
from hermeslab import engine, hermes, session

TOOL_DELTA = b'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"call_1"}]} }]}\n\n'
STREAM_END = b"data: [DONE]\n\n"


class Stub(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.server.redirect:
            self.send_response(302)
            self.send_header("Location", f"http://{HOST}:{self.server.server_port}/redirected")
            self.send_header("Content-Length", "0")
            self.end_headers()
        else:
            self.respond(json.dumps({"data": [{"id": "stub"}]}).encode())

    def respond(self, body, close=False):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        if close:
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        data = json.loads(body)
        kind = data["messages"][0]["content"]
        stub = self.server
        with stub.lock:
            stub.calls.append(kind)
            stub.active += 1
            stub.peak = max(stub.peak, stub.active)
            stub.headers = dict(self.headers.items())
            stub.payload = data
        try:
            if kind == "broken":
                self.send_response(200)
                self.send_header("Content-Length", "100")
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(b"truncated")
                self.close_connection = True
            elif data.get("stream"):
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(TOOL_DELTA)
                self.wfile.flush()
                stub.started.set()
                stub.release.wait(5)
                if kind == "truncated-stream":
                    # Valid HTTP EOF, but no OpenAI stream completion event.
                    self.close_connection = True
                    return
                invalid_endings = {
                    "false-terminal": b'data: {"text":"[DONE]"}\n\n',
                    "multi-data-terminal": b"data: first\ndata: [DONE]\n\n",
                    "unframed-terminal": b"data: [DONE]\n",
                    "long-false-terminal": b"data: " + b"x" * 70000 + b"data: [DONE]\n\n",
                }
                if kind in invalid_endings:
                    self.wfile.write(invalid_endings[kind])
                    self.close_connection = True
                    return
                if kind == "fragmented-terminal":
                    for piece in (b"data: [", b"DONE]", b"\r\n", b"\r\n"):
                        self.wfile.write(piece)
                        self.wfile.flush()
                        time.sleep(0.02)
                else:
                    self.wfile.write(STREAM_END)
                self.close_connection = True
            elif kind == "session client":
                self.respond(b'{"choices":[{"message":{"content":"local reply"},"finish_reason":"stop"}]}')
            else:
                if kind == "hold":
                    stub.started.set()
                    stub.release.wait(5)
                self.respond(body, close=(kind == "complete-close"))
        finally:
            with stub.lock:
                stub.active -= 1


def connect(port):
    return http.client.HTTPConnection(HOST, port, timeout=5)


def submit(conn, kind, stream=False, **kwargs):
    payload = {"model": "stub", "messages": [{"role": "user", "content": kind}], "stream": stream, **kwargs}
    conn.request("POST", CHAT, json.dumps(payload).encode(),
                 {"Content-Type": "application/json", "Authorization": "Bearer test-placeholder"})
    return payload


class BrokerTests(unittest.TestCase):
    def setUp(self):
        self.stub = ThreadingHTTPServer((HOST, 0), Stub)
        self.stub.started, self.stub.release = threading.Event(), threading.Event()
        self.stub.lock = threading.Lock()
        self.stub.calls, self.stub.active, self.stub.peak = [], 0, 0
        self.stub.redirect = False
        self.thread = threading.Thread(target=self.stub.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self.thread.start()
        self.addCleanup(self.close_stub)

    def close_stub(self):
        self.stub.release.set()
        self.stub.shutdown()
        self.thread.join()
        self.stub.server_close()

    def broker(self, **kwargs):
        return self.enterContext(Broker(self.stub.server_port, **kwargs))

    def request(self, port, kind):
        with contextlib.closing(connect(port)) as conn:
            payload = submit(conn, kind)
            response = conn.getresponse()
            return response.status, response.getheader("X-Request-Id"), json.loads(response.read()), payload

    def queued(self, broker, count):
        deadline = time.monotonic() + 2
        while broker.snapshot()["queued"] != count and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual(broker.snapshot()["queued"], count)

    def test_fixed_routes_and_request_ids(self):
        broker = self.broker()
        status, request_id, value, payload = self.request(broker.port, "normal")
        self.assertEqual((status, value), (200, payload))
        self.assertEqual(len(request_id), 32)
        self.assertEqual(self.stub.headers["X-Request-Id"], request_id)
        self.assertNotIn("Authorization", self.stub.headers)
        with contextlib.closing(connect(broker.port)) as conn:
            conn.request("GET", "/v1/private")
            self.assertEqual(conn.getresponse().status, 404)
        with contextlib.closing(connect(broker.port)) as conn:
            conn.request("GET", MODELS, headers={"Host": "untrusted.example"})
            self.assertEqual(conn.getresponse().status, 400)
        with self.assertRaises(ValueError):
            Broker("https://untrusted.example")

    def test_sse_tool_delta_is_forwarded_before_completion(self):
        broker = self.broker()
        with contextlib.closing(connect(broker.port)) as conn:
            payload = submit(conn, "stream", stream=True,
                             tools=[{"type": "function", "function": {"name": "lookup"}}])
            response = conn.getresponse()
            self.assertEqual(self.stub.payload, payload)
            self.assertEqual(response.getheader("Content-Type"), "text/event-stream")
            self.assertEqual(response.read(len(TOOL_DELTA)), TOOL_DELTA)
            snapshot = broker.snapshot()
            self.assertTrue(snapshot["active"])
            self.assertIsNotNone(snapshot["last_activity_monotonic"])
            self.assertGreaterEqual(snapshot["heartbeat_monotonic"], snapshot["active_since_monotonic"])
            self.stub.release.set()
            self.assertEqual(response.read(), STREAM_END)

    def test_fifo_and_capacity(self):
        broker = self.broker(queue_limit=2)
        with ThreadPoolExecutor(3) as pool:
            first = pool.submit(self.request, broker.port, "hold")
            self.assertTrue(self.stub.started.wait(2))
            second = pool.submit(self.request, broker.port, "second")
            self.queued(broker, 1)
            third = pool.submit(self.request, broker.port, "third")
            self.queued(broker, 2)
            status, _, message, _ = self.request(broker.port, "overflow")
            self.assertEqual(status, 503)
            self.assertIn("queue full", message["error"]["message"])
            self.stub.release.set()
            self.assertEqual([f.result(timeout=5)[0] for f in (first, second, third)], [200, 200, 200])
        self.assertEqual(self.stub.calls, ["hold", "second", "third"])
        self.assertEqual(self.stub.peak, 1)

    def test_queued_disconnect_and_timeout_do_not_reach_engine(self):
        broker = self.broker(queue_limit=1, queue_timeout=0.35)
        with ThreadPoolExecutor(1) as pool:
            first = pool.submit(self.request, broker.port, "hold")
            self.assertTrue(self.stub.started.wait(2))
            with contextlib.closing(connect(broker.port)) as conn:
                submit(conn, "cancelled")
                self.queued(broker, 1)
                conn.sock.shutdown(socket.SHUT_RDWR)
            self.queued(broker, 0)
            status, _, message, _ = self.request(broker.port, "expired")
            self.assertEqual(status, 503)
            self.assertIn("queue timeout", message["error"]["message"])
            self.stub.release.set()
            self.assertEqual(first.result(timeout=5)[0], 200)
        self.assertEqual(self.stub.calls, ["hold"])

    def test_active_disconnect_drains_before_releasing_slot(self):
        broker = self.broker()
        with contextlib.closing(connect(broker.port)) as conn, ThreadPoolExecutor(1) as pool:
            submit(conn, "stream", stream=True)
            client = conn.sock
            response = conn.getresponse()
            self.assertEqual(response.read(len(TOOL_DELTA)), TOOL_DELTA)
            client.shutdown(socket.SHUT_RDWR)
            response.close()
            next_request = pool.submit(self.request, broker.port, "next")
            self.queued(broker, 1)
            self.assertEqual(self.stub.calls, ["stream"])
            self.stub.release.set()
            self.assertEqual(next_request.result(timeout=5)[0], 200)
        self.assertEqual(self.stub.calls, ["stream", "next"])
        self.assertEqual(self.stub.peak, 1)

    def test_incomplete_upstream_response_blocks_next_request(self):
        broker = self.broker()
        with contextlib.closing(connect(broker.port)) as conn:
            submit(conn, "broken")
            with self.assertRaises(http.client.IncompleteRead):
                conn.getresponse().read()
        status, _, _, _ = self.request(broker.port, "refused")
        self.assertEqual(status, 503)
        self.assertFalse(broker.snapshot()["ready"])
        self.assertEqual(self.stub.calls, ["broken"])

    def test_stream_eof_without_terminal_event_blocks_next_request(self):
        incomplete_streams = ("truncated-stream", "false-terminal", "multi-data-terminal",
                              "unframed-terminal", "long-false-terminal")
        for kind in incomplete_streams:
            with self.subTest(kind=kind), Broker(self.stub.server_port) as broker:
                self.stub.release.set()
                with contextlib.closing(connect(broker.port)) as conn:
                    submit(conn, kind, stream=True)
                    self.assertTrue(conn.getresponse().read().startswith(TOOL_DELTA))
                status, _, _, _ = self.request(broker.port, "refused")
                self.assertEqual(status, 503)
                self.assertFalse(broker.snapshot()["ready"])
        self.assertEqual(self.stub.calls, list(incomplete_streams))

    def test_fragmented_crlf_terminal_event_allows_next_request(self):
        broker = self.broker()
        self.stub.release.set()
        with contextlib.closing(connect(broker.port)) as conn:
            submit(conn, "fragmented-terminal", stream=True)
            self.assertEqual(conn.getresponse().read(), TOOL_DELTA + b"data: [DONE]\r\n\r\n")
        self.assertEqual(self.request(broker.port, "next")[0], 200)
        self.assertTrue(broker.snapshot()["ready"])

    def test_connection_close_with_complete_body_allows_next_request(self):
        broker = self.broker()
        self.assertEqual(self.request(broker.port, "complete-close")[0], 200)
        self.assertEqual(self.request(broker.port, "second")[0], 200)
        self.assertTrue(broker.snapshot()["ready"])

    def test_fixed_upstream_rejects_redirects(self):
        broker = self.broker()
        self.stub.redirect = True
        with self.assertRaises(urllib.error.HTTPError) as error:
            engine.models_endpoint(self.stub.server_port)
        self.assertEqual(error.exception.code, 302)
        with contextlib.closing(connect(broker.port)) as conn:
            conn.request("GET", MODELS)
            self.assertEqual(conn.getresponse().status, 502)
        self.assertFalse(broker.snapshot()["ready"])

    def test_close_interrupts_broker_transport_and_refuses_more_work(self):
        broker = self.broker()
        with contextlib.closing(connect(broker.port)) as conn:
            submit(conn, "stream", stream=True)
            response = conn.getresponse()
            self.assertEqual(response.read(len(TOOL_DELTA)), TOOL_DELTA)
            broker.close()
            self.assertEqual(response.read(), b"")
        self.stub.release.set()
        self.assertFalse(broker.snapshot()["ready"])
        with contextlib.closing(connect(broker.port)) as conn:
            with self.assertRaises(OSError):
                conn.request("GET", MODELS)

    def test_session_chat_uses_advertised_broker(self):
        broker = self.broker()
        state = {"port": 1, "broker_port": broker.port, "model_id": "stub"}
        messages = [{"role": "user", "content": "session client"}]
        with (patch.object(session, "touch"),
              patch.object(session.activity, "Client", return_value=contextlib.nullcontext())):
            text, _, _ = session.chat(messages, session=state)
        self.assertEqual(text, "local reply")
        self.assertEqual(self.stub.calls, ["session client"])
        with self.assertRaisesRegex(RuntimeError, "invalid loopback"):
            session.chat(messages, session={**state, "broker_port": "unexpected"})

    def test_hermes_profile_pins_auxiliary_and_delegation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            python = root / "venv" / "Scripts" / "python.exe"
            for state, port in (({"port": 18080, "broker_port": 18081}, 18081), ({"port": 18080}, 18080)):
                with self.subTest(state=state):
                    profile = root / "hermes"
                    with (patch.object(hermes, "hermes_python", return_value=python),
                          patch.dict(os.environ, {"CUSTOM_BASE_URL": "https://untrusted.example",
                                                       "OPENROUTER_API_KEY": "test-value", "AWS_SECRET_ACCESS_KEY": "test-value"})):
                        command, env = hermes.profile_env(profile, {**state, "model_id": "stub", "context": 4096},
                                                           root, 5, interactive=True)
                    endpoint = f"http://{HOST}:{port}/v1"
                    config = json.loads((profile / "config.yaml").read_text(encoding="utf-8"))
                    self.assertEqual(config["model"]["provider"], "custom:athena-local")
                    self.assertEqual(config["providers"]["athena-local"]["base_url"], endpoint)
                    self.assertEqual(command[command.index("--base-url") + 1], endpoint)
                    self.assertEqual(config["fallback_providers"], [])
                    self.assertIsNone(config["fallback_model"])
                    self.assertIn("goal_judge", config["auxiliary"])
                    for route in config["auxiliary"].values():
                        self.assertEqual((route["base_url"], route["api_mode"]), (endpoint, "chat_completions"))
                        self.assertEqual(route["fallback_chain"], [])
                    self.assertEqual(config["delegation"]["base_url"], endpoint)
                    self.assertEqual(config["delegation"]["max_concurrent_children"], 1)
                    self.assertEqual(config["delegation"]["fallback_providers"], [])
                    self.assertFalse(config["kanban"]["dispatch_in_gateway"])
                    self.assertFalse(config["subagent_auto_approve"])
                    self.assertEqual(env["OPENAI_BASE_URL"], endpoint)
                    self.assertFalse({"CUSTOM_BASE_URL", "OPENROUTER_API_KEY", "AWS_SECRET_ACCESS_KEY"} & env.keys())

    def test_reports_stub_loopback_overhead(self):
        broker = self.broker()
        timings = {self.stub.server_port: [], broker.port: []}
        for _ in range(32):
            for port in timings:
                start = time.perf_counter()
                with contextlib.closing(connect(port)) as conn:
                    conn.request("GET", MODELS)
                    self.assertEqual(json.loads(conn.getresponse().read()), {"data": [{"id": "stub"}]})
                timings[port].append(1000 * (time.perf_counter() - start))
        direct = statistics.median(timings[self.stub.server_port])
        proxy = statistics.median(timings[broker.port])
        print(f"Stub localhost median over 32 pairs: direct={direct:.2f} ms, broker={proxy:.2f} ms")


if __name__ == "__main__":
    unittest.main()
