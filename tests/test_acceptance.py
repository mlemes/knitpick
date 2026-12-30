"""Black-box HTTP acceptance tests for the Knitpick server."""

import http.cookiejar
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request


class KnitpickAcceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = os.path.join(cls.tmp.name, "runs.sqlite3")
        cls.start_server()

    @classmethod
    def tearDownClass(cls):
        cls.stop_server()
        cls.tmp.cleanup()

    @classmethod
    def start_server(cls, offline=True, fixed_clock=False):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            cls.port = sock.getsockname()[1]
        cls.base = f"http://127.0.0.1:{cls.port}"
        cls.log = tempfile.TemporaryFile(mode="w+t")  # noqa: SIM115 - closed in stop_server
        if fixed_clock:
            # Keep the limiter's clock stable only in this rate-limit subprocess.
            command = [
                "-c",
                (
                    "from types import SimpleNamespace; import sys, uvicorn; "
                    "import knitpick.server as server; "
                    "server.time = SimpleNamespace(monotonic=lambda: 1000.0); "
                    "server.ReceiptStore.put = lambda *args, **kwargs: None; "
                    "uvicorn.run(server.build_app(sys.argv[2], True), "
                    "host='127.0.0.1', port=int(sys.argv[1]), access_log=False, "
                    "limit_concurrency=64, timeout_keep_alive=5)"
                ),
                str(cls.port),
                cls.db,
            ]
        else:
            command = [
                "-m",
                "knitpick.server",
                *(["--offline"] if offline else []),
                "--host",
                "127.0.0.1",
                "--port",
                str(cls.port),
                "--db",
                cls.db,
            ]
        cls.proc = subprocess.Popen(
            [sys.executable, *command],
            env=None if offline else {**os.environ, "PATH": cls.tmp.name},
            stdout=cls.log,
            stderr=subprocess.STDOUT,
        )
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if cls.proc.poll() is not None:
                cls.log.seek(0)
                output = cls.log.read()
                cls.log.close()
                cls.tmp.cleanup()
                raise RuntimeError(
                    f"Knitpick server failed to start (is knitpick.server missing?):\n{output}"
                )
            try:
                with urllib.request.urlopen(cls.base + "/", timeout=0.2):
                    return
            except (OSError, urllib.error.URLError):
                time.sleep(0.05)
        cls.stop_server()
        cls.tmp.cleanup()
        raise RuntimeError("Knitpick server did not become ready within 10 seconds")

    @classmethod
    def stop_server(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
            cls.proc.wait(timeout=5)
        cls.log.close()

    def client(self):
        return urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
        )

    def request(self, client, path, payload=None):
        data = None if payload is None else json.dumps(payload).encode()
        headers = {} if data is None else {"Content-Type": "application/json"}
        request = urllib.request.Request(self.base + path, data=data, headers=headers)
        try:
            response = client.open(request, timeout=5)
        except urllib.error.HTTPError as exc:
            response = exc
        with response:
            body = response.read()
            return response.status, response.headers, body

    def json_request(self, client, path, payload=None):
        status, headers, body = self.request(client, path, payload)
        self.assertEqual(headers.get_content_type(), "application/json")
        return status, json.loads(body)

    def assert_frame(self, frame):
        self.assertIsInstance(frame, dict)
        for key, values in {
            "motif": ("reindeer", "tree"),
            "yarn": ("red", "green"),
            "trim": ("light", "dark"),
            "prediction": ("reindeer", "tree"),
        }.items():
            self.assertIn(frame[key], values)
        self.assertIsInstance(frame["confidence"], (int, float))
        self.assertFalse(isinstance(frame["confidence"], bool))
        self.assertTrue(0.5 <= frame["confidence"] <= 1)
        self.assertIsInstance(frame["rows"], list)
        self.assertEqual(len(frame["rows"]), 24)
        for row in frame["rows"]:
            self.assertRegex(row, r"^[01]{24}$")

    def test_home_and_preview_presets(self):
        client = self.client()
        status, headers, _ = self.request(client, "/")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get_content_type(), "text/html")
        for sample in range(4):
            with self.subTest(sample=sample):
                status, preview = self.json_request(client, f"/api/preview?sample={sample}")
                self.assertEqual(status, 200)
                self.assertEqual(preview["mode"], "offline")
                self.assert_frame(preview["original"])
                swatch = preview["original"]
                self.assertEqual(
                    (swatch["yarn"], swatch["motif"]),
                    [
                        ("red", "reindeer"),
                        ("green", "tree"),
                        ("green", "reindeer"),
                        ("red", "tree"),
                    ][sample],
                )

    def test_preview_exposes_only_the_measured_observation(self):
        client = self.client()
        for sample in range(4):
            status, preview = self.json_request(client, f"/api/preview?sample={sample}")
            self.assertEqual(status, 200)
            self.assertEqual(set(preview), {"mode", "original", "changed"})
            status, receipt = self.json_request(client, "/api/runs", {"sample": sample})
            self.assertEqual(status, 200)
            self.assertEqual(preview["original"], receipt["original"])
            self.assertEqual(preview["changed"], receipt["changed"])
            if sample < 2:
                self.assertEqual(preview["original"]["rows"], preview["changed"]["rows"])
                self.assertNotEqual(
                    preview["original"]["prediction"], preview["changed"]["prediction"]
                )
            else:
                self.assertIsNone(preview["changed"])

    def test_default_run_receipt_and_flip(self):
        client = self.client()
        status, receipt = self.json_request(client, "/api/runs", {"sample": 0})
        self.assertEqual(status, 200)
        self.assertIsInstance(receipt["id"], str)
        self.assertTrue(receipt["id"])
        self.assertEqual(receipt["mode"], "offline")
        self.assertEqual(receipt["sample"], 0)
        self.assertIn(receipt["status"], ("keep", "reject", "no_flip", "baseline_error"))
        for key in ("original", "changed", "repaired"):
            if receipt[key] is not None:
                self.assert_frame(receipt[key])
        self.assert_frame(receipt["original"])
        self.assertIsNotNone(receipt["changed"])
        self.assertNotEqual(receipt["original"]["prediction"], receipt["changed"]["prediction"])
        self.assertIsInstance(receipt["reason"], str)
        self.assertEqual(receipt["retrieval"]["source"], "offline")
        self.assertIsInstance(receipt["retrieval"]["ids"], list)
        self.assertTrue(all(isinstance(item, str) for item in receipt["retrieval"]["ids"]))
        scores = receipt["scores"]
        self.assertIsInstance(scores, dict)
        for key in ("baseline", "random", "matched", "total"):
            self.assertIsInstance(scores[key], (int, float))
            self.assertFalse(isinstance(scores[key], bool))
            self.assertGreaterEqual(scores[key], 0)
        self.assertGreater(scores["total"], 0)
        for key in ("baseline", "random", "matched"):
            self.assertLessEqual(scores[key], scores["total"])

    def test_invalid_inputs_return_json_errors(self):
        client = self.client()
        for payload in (
            {},
            {"sample": -1},
            {"sample": 4},
            {"sample": True},
            {"sample": "0"},
            {"sample": 0.0},
            {"sample": 0, "extra": 1},
        ):
            with self.subTest(payload=payload):
                status, result = self.json_request(client, "/api/runs", payload)
                self.assertTrue(400 <= status < 500)
                self.assertIsInstance(result["error"], str)
                self.assertTrue(result["error"])
        for query in ("-1", "4", "abc", "0.0"):
            with self.subTest(query=query):
                status, result = self.json_request(client, f"/api/preview?sample={query}")
                self.assertTrue(400 <= status < 500)
                self.assertIsInstance(result["error"], str)

    def test_session_isolation_and_restart(self):
        owner, other = self.client(), self.client()
        status, receipt = self.json_request(owner, "/api/runs", {"sample": 0})
        self.assertEqual(status, 200)
        path = "/api/runs/" + receipt["id"]
        status, fetched = self.json_request(owner, path)
        self.assertEqual(status, 200)
        self.assertEqual(fetched, receipt)
        status, error = self.json_request(other, path)
        self.assertEqual(status, 404)
        self.assertIsInstance(error["error"], str)
        type(self).stop_server()
        type(self).start_server()
        status, fetched = self.json_request(owner, path)
        self.assertEqual(status, 200)
        self.assertEqual(fetched, receipt)
        status, _ = self.json_request(other, path)
        self.assertEqual(status, 404)

    def test_outage_never_invents_live_results(self):
        type(self).stop_server()
        try:
            type(self).start_server(offline=False)
            browser = self.client()
            status, measured = self.json_request(browser, "/api/preview?sample=0")
            self.assertEqual(status, 200)
            self.assertEqual(measured["changed"]["prediction"], "tree")
            self.assertNotIn("scores", measured)
            for _ in range(11):
                self.assertEqual(self.json_request(browser, "/api/runs", {"sample": 2})[0], 200)
            status, data = self.json_request(browser, "/api/runs", {"sample": 0})
            self.assertEqual(status, 503)
            self.assertIn("Pinecone", data["error"])
            self.assertNotIn("scores", data)
            self.assertEqual(self.json_request(browser, "/api/runs", {"sample": 2})[0], 200)
            self.assertEqual(self.json_request(browser, "/api/runs", {"sample": 2})[0], 429)
        finally:
            type(self).stop_server()
            type(self).start_server()
        status, data = self.json_request(self.client(), "/api/runs", {"sample": 0})
        self.assertEqual((status, data["mode"]), (200, "offline"))

    def test_browser_origin_and_fly_tls(self):
        def post(origin, body, content_type="application/json"):
            req = urllib.request.Request(
                self.base + "/api/runs",
                data=body,
                headers={
                    "Origin": origin,
                    "Host": "knitpick-test.sprites.app",
                    "Content-Type": content_type,
                },
            )
            try:
                return self.client().open(req, timeout=4)
            except urllib.error.HTTPError as err:
                return err

        ours = "https://knitpick-test.sprites.app"
        with post(ours, b'{"sample":0}') as result:
            self.assertEqual(result.status, 200)
            self.assertIn("Secure", result.headers["Set-Cookie"])
            self.assertIn("HttpOnly", result.headers["Set-Cookie"])
            self.assertIn("frame-ancestors 'none'", result.headers["Content-Security-Policy"])
        for origin in ["https://example.org", "null", "http://knitpick-test.sprites.app"]:
            with post(origin, b'{"sample":0}') as result:
                self.assertEqual(result.status, 403)
        for body, status, kind in [
            (b'{"sample":1,"sample":0}', 400, "application/json"),
            (b" " * 1025, 413, "application/json"),
            (b"{}", 415, "text/plain"),
        ]:
            with post(ours, body, kind) as result:
                self.assertEqual(result.status, status)

    def test_concurrent_visitors_and_bounded_runs(self):
        from concurrent.futures import ThreadPoolExecutor

        clients = [self.client() for _ in range(3)]
        with ThreadPoolExecutor(3) as pool:
            receipts = list(
                pool.map(
                    lambda client: self.json_request(client, "/api/runs", {"sample": 1}), clients
                )
            )
        for i, (status, data) in enumerate(receipts):
            self.assertEqual(status, 200)
            path = "/api/runs/" + data["id"]
            self.assertEqual(self.json_request(clients[i], path)[0], 200)
            self.assertEqual(self.json_request(clients[(i + 1) % 3], path)[0], 404)
        for _ in range(11):
            self.assertEqual(self.json_request(clients[0], "/api/runs", {"sample": 2})[0], 200)
        self.assertEqual(self.json_request(clients[0], "/api/runs", {"sample": 2})[0], 429)
        self.assertEqual(self.json_request(clients[1], "/api/runs", {"sample": 2})[0], 200)

    def test_fresh_cookies_cannot_reset_the_source_or_global_limit(self):
        def start(address=None):
            headers = {"Content-Type": "application/json"}
            if address:
                headers["Fly-Client-IP"] = address
            req = urllib.request.Request(self.base + "/api/runs", b'{"sample":2}', headers)
            try:
                with self.client().open(req, timeout=4) as response:
                    return response.status
            except urllib.error.HTTPError as exc:
                return exc.code

        type(self).stop_server()
        type(self).start_server(fixed_clock=True)
        try:
            for _ in range(30):
                self.assertEqual(start(), 200)
            self.assertEqual(start(), 429)
            self.assertEqual(start("malformed"), 429)
            for address in ("2001:db8::1", "192.0.2.1", "192.0.2.2"):
                for _ in range(30):
                    self.assertEqual(start(address), 200)
            self.assertEqual(start("192.0.2.3"), 429)
        finally:
            type(self).stop_server()
            type(self).start_server()


if __name__ == "__main__":
    unittest.main()
