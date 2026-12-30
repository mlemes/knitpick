"""Black-box tests for the session-owned v2 HTTP API (offline only)."""

import concurrent.futures
import datetime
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


class V2API(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "runs.sqlite3")
        self.start_server()

    def tearDown(self):
        self.stop_server()
        self.tmp.cleanup()

    def start_server(self):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        self.base = f"http://127.0.0.1:{port}"
        with tempfile.TemporaryFile(mode="w+t") as log:
            self.proc = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "knitpick.server",
                    "--offline",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(port),
                    "--db",
                    self.db,
                ],
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                if self.proc.poll() is not None:
                    log.seek(0)
                    self.fail("server failed to start: " + log.read())
                try:
                    with urllib.request.urlopen(self.base + "/", timeout=0.2):
                        return
                except (OSError, urllib.error.URLError):
                    time.sleep(0.05)
            self.fail("server did not start")

    def stop_server(self):
        self.proc.terminate()
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait(timeout=5)

    def client(self):
        return urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
        )

    def request(self, client, path, payload=None, raw=None, headers=None):
        data = (
            raw if raw is not None else (None if payload is None else json.dumps(payload).encode())
        )
        request = urllib.request.Request(
            self.base + path,
            data=data,
            headers=headers
            if headers is not None
            else ({} if data is None else {"Content-Type": "application/json"}),
        )
        try:
            response = client.open(request, timeout=10)
        except urllib.error.HTTPError as exc:
            response = exc
        with response:
            self.assertEqual(response.headers.get_content_type(), "application/json")
            return response.status, response.headers, json.loads(response.read())

    def suite(self, client):
        status, headers, body = self.request(client, "/api/v2/suite")
        self.assertEqual(status, 200)
        self.assertEqual(set(body), {"revision", "receipt"})
        return headers, body

    def post(self, client, sample=0, revision=0, action="compare"):
        return self.request(
            client,
            "/api/v2/reviews",
            {
                "sample": sample,
                "revision": revision,
                "action": action,
            },
        )

    def error(self, status, body, expected=None):
        if expected is None:
            self.assertTrue(400 <= status < 500, status)
        else:
            self.assertEqual(status, expected)
        self.assertEqual(set(body), {"error"})
        self.assertIsInstance(body["error"], str)
        self.assertTrue(body["error"])

    def assert_receipt(self, receipt):
        self.assertEqual(receipt["version"], 2)
        self.assertEqual(receipt["mode"], "offline")
        self.assertIn(receipt["sample"], range(4))
        self.assertIn(receipt["action"], ("compare", "shape-only"))
        self.assertNotIn("session", receipt)
        saved = datetime.datetime.fromisoformat(receipt["saved_at"])
        self.assertIsNotNone(saved.utcoffset())
        self.assertEqual(saved.utcoffset(), datetime.timedelta(0))
        for frame in ("original", "changed", "repaired"):
            self.assertIsInstance(receipt[frame], dict)
            self.assertIn(receipt[frame]["prediction"], ("tree", "reindeer"))
        for key in ("reference", "challenger"):
            model = receipt[key]
            self.assertEqual(set(model), {"kind", "sample", "ids"})
            self.assertIn(model["kind"], ("repair", "shape-only"))
            self.assertIn(model["sample"], (0, 1))
            self.assertEqual(len(model["ids"]), 8 if model["kind"] == "repair" else 0)
            self.assertTrue(all(isinstance(item, str) and item for item in model["ids"]))
            self.assertEqual(len(set(model["ids"])), len(model["ids"]))
        self.assertEqual(
            receipt["validation"],
            {"before": 72, "after": 72, "total": 96, "gained": 24, "lost": 24},
        )
        self.assertIn(receipt["verdict"], ("block", "promote", "keep"))
        self.assertIsInstance(receipt["reason"], str)
        self.assertTrue(receipt["reason"])
        losses = gains = 0
        for case in receipt["cases"]:
            self.assertIn(case["sample"], (0, 1))
            self.assertEqual(case["expected"], ("reindeer", "tree")[case["sample"]])
            self.assertEqual(len(case["before"]), 2)
            self.assertEqual(len(case["after"]), 2)
            for before, after in zip(case["before"], case["after"]):
                self.assertIn(before, ("tree", "reindeer"))
                self.assertIn(after, ("tree", "reindeer"))
                losses += before == case["expected"] and after != case["expected"]
                gains += before != case["expected"] and after == case["expected"]
        self.assertEqual((receipt["lost"], receipt["gained"]), (losses, gains))
        if losses:
            self.assertEqual(receipt["verdict"], "block")

    def test_session_isolation_cookie_and_restart(self):
        owner, other = self.client(), self.client()
        headers, empty = self.suite(owner)
        self.assertEqual(empty, {"revision": 0, "receipt": None})
        self.assertIn("httponly", headers["Set-Cookie"].lower())
        self.assertEqual(self.suite(other)[1], empty)
        status, _, result = self.post(owner)
        self.assertEqual(status, 200)
        self.assertEqual(result["revision"], 1)
        self.assertEqual(self.suite(owner)[1], result)
        self.assertEqual(self.suite(other)[1], empty)
        self.stop_server()
        self.start_server()
        self.assertEqual(self.suite(owner)[1], result)
        self.assertEqual(self.suite(other)[1], empty)
        self.assertEqual(self.suite(self.client())[1], empty)

    def test_compare_receipt_and_reload(self):
        client = self.client()
        self.suite(client)
        status, _, result = self.post(client)
        self.assertEqual(status, 200)
        self.assertEqual(set(result), {"revision", "receipt"})
        self.assertEqual(result["revision"], 1)
        self.assert_receipt(result["receipt"])
        self.assertEqual({case["sample"] for case in result["receipt"]["cases"]}, {0, 1})
        self.assertEqual(self.suite(client)[1], result)

    def test_shape_only_promotes_and_repeat_retains_champion(self):
        client = self.client()
        self.suite(client)
        status, _, first = self.post(client)
        self.assertEqual(status, 200)
        status, _, shape = self.post(client, revision=1, action="shape-only")
        self.assertEqual(status, 200)
        self.assertEqual(shape["revision"], 2)
        receipt = shape["receipt"]
        self.assertEqual(receipt["challenger"]["kind"], "shape-only")
        self.assertEqual(receipt["challenger"]["ids"], [])
        self.assertEqual(receipt["verdict"], "promote")
        self.assertEqual(receipt["lost"], 0)
        self.assertEqual(
            {c["sample"] for c in receipt["cases"]},
            {c["sample"] for c in first["receipt"]["cases"]},
        )
        status, _, again = self.post(client, revision=2)
        self.assertEqual(status, 200)
        self.assertEqual(again["revision"], 3)
        self.assertEqual(again["receipt"]["reference"], receipt["challenger"])

    def test_stale_and_duplicate_requests_do_not_mutate(self):
        client = self.client()
        self.suite(client)
        status, _, first = self.post(client)
        self.assertEqual(status, 200)
        status, _, error = self.post(client, sample=1)
        self.error(status, error, 409)
        status, _, error = self.post(client)
        self.error(status, error, 409)
        self.assertEqual(self.suite(client)[1], first)

    def test_concurrent_same_revision_commits_at_most_once(self):
        client = self.client()
        self.suite(client)
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: self.post(client), range(2)))
        self.assertEqual(sorted(r[0] for r in results), [200, 409])
        committed = next(r[2] for r in results if r[0] == 200)
        self.assertEqual(committed["revision"], 1)
        self.assertEqual(self.suite(client)[1], committed)

    def test_reset_and_missing_reference(self):
        client = self.client()
        self.suite(client)
        status, _, error = self.post(client, action="shape-only")
        self.error(status, error, 409)
        self.assertEqual(self.suite(client)[1], {"revision": 0, "receipt": None})
        self.assertEqual(self.post(client)[0], 200)
        status, _, reset = self.post(client, revision=1, action="reset")
        self.assertEqual(status, 200)
        self.assertEqual(reset, {"revision": 2, "receipt": None})
        self.assertEqual(self.suite(client)[1], reset)
        status, _, error = self.post(client, revision=2, action="shape-only")
        self.error(status, error, 409)
        self.assertEqual(self.suite(client)[1], reset)

    def test_non_review_outcomes_do_not_save(self):
        client = self.client()
        self.suite(client)
        for sample in (2, 3):
            with self.subTest(sample=sample):
                status, _, result = self.post(client, sample=sample)
                self.assertEqual(status, 200)
                self.assertEqual(result["revision"], 0)
                self.assertIn(result["receipt"]["status"], ("baseline_error", "no_flip", "reject"))
                self.assertEqual(self.suite(client)[1], {"revision": 0, "receipt": None})

    def test_invalid_input_and_missing_cookie(self):
        status, _, error = self.post(self.client())
        self.error(status, error)
        client = self.client()
        self.suite(client)
        invalid = [
            {},
            {"sample": 0, "revision": 0},
            *(
                {"sample": value, "revision": 0, "action": "compare"}
                for value in (-1, 4, True, 0.0, "0", None)
            ),
            *(
                {"sample": 0, "revision": value, "action": "compare"}
                for value in (-1, True, 0.0, "0", None)
            ),
            *({"sample": 0, "revision": 0, "action": value} for value in ("", "COMPARE", None, 1)),
            {"sample": 0, "revision": 0, "action": "compare", "extra": 1},
            [],
            None,
        ]
        for payload in invalid:
            with self.subTest(payload=payload):
                raw = json.dumps(payload).encode()
                status, _, error = self.request(client, "/api/v2/reviews", raw=raw)
                self.error(status, error, 400)
        for raw in (
            b'{"sample":0,"sample":1,"revision":0,"action":"compare"}',
            b'{"sample":0,"revision":0,"revision":0,"action":"compare"}',
            b'{"sample":0,"revision":0,"action":"compare","action":"reset"}',
            b"{",
        ):
            with self.subTest(raw=raw):
                status, _, error = self.request(client, "/api/v2/reviews", raw=raw)
                self.error(status, error, 400)
        self.assertEqual(self.suite(client)[1], {"revision": 0, "receipt": None})


if __name__ == "__main__":
    unittest.main()
