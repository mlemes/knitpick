"""Focused offline tests of v2 handler limits and durable session state."""

import asyncio
import json
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from fastapi import Request

from knitpick import engine, gateway, server, suite


def request(method="GET", path="/api/v2/suite", body=b"", headers=()):
    items = [(b"host", b"localhost"), *headers]
    if method == "POST":
        items += [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode()),
        ]
    sent = False

    async def receive():
        nonlocal sent
        if sent:
            return {"type": "http.disconnect"}
        sent = True
        return {"type": "http.request", "body": body, "more_body": False}

    return Request(
        {
            "type": "http",
            "method": method,
            "path": path,
            "scheme": "http",
            "query_string": b"",
            "headers": items,
        },
        receive,
    )


def data(response):
    return json.loads(response.body)


class V2Limits(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = Path(self.temp.name) / "test.sqlite"
        self.app = server.build_app(self.db)
        self.get = next(r.endpoint for r in self.app.routes if r.path == "/api/v2/suite")
        self.post = next(r.endpoint for r in self.app.routes if r.path == "/api/v2/reviews")
        self.v1 = next(
            r.endpoint for r in self.app.routes if r.path == "/api/runs" and "POST" in r.methods
        )

    async def open(self, headers=()):
        return await self.get(request(headers=headers))

    def cookie(self, response):
        return response.headers["set-cookie"].split(";", 1)[0].encode()

    async def review(self, cookie, revision=0, headers=()):
        body = json.dumps({"sample": 0, "revision": revision, "action": "compare"}).encode()
        return await self.post(
            request("POST", "/api/v2/reviews", body, [(b"cookie", cookie), *headers])
        )

    def counts(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            return tuple(
                db.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
                for name in ("suites_v2", "decisions_v2")
            )

    async def test_second_query_failure_preserves_empty_state_and_retry(self):
        cookie = self.cookie(await self.open())
        calls = 0

        def fail_second(vector, filters, k):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise gateway.ConnectorError("failure")
            return engine.local_query(vector, filters, k)

        with patch.object(gateway, "query", fail_second):
            failed = await self.review(cookie)
        self.assertEqual(calls, 2)
        self.assertEqual(failed.status_code, 503)
        self.assertEqual(failed.headers["retry-after"], "5")
        self.assertEqual(
            data(await self.open([(b"cookie", cookie)])), {"revision": 0, "receipt": None}
        )
        self.assertEqual(self.counts(), (1, 0))
        with patch.object(gateway, "query", engine.local_query):
            retry = await self.review(cookie)
        self.assertEqual(retry.status_code, 200)
        self.assertEqual(data(retry)["revision"], 1)
        self.assertIsNotNone(data(retry)["receipt"])

    async def test_saved_review_query_failure_preserves_receipt_and_retry(self):
        cookie = self.cookie(await self.open())
        with patch.object(gateway, "query", engine.local_query):
            first = await self.review(cookie)
        self.assertEqual(first.status_code, 200)
        calls = 0

        def fail_query(vector, filters, k):
            nonlocal calls
            calls += 1
            raise gateway.ConnectorError("failure")

        with patch.object(gateway, "query", fail_query):
            failed = await self.review(cookie, 1)
        self.assertEqual(calls, 1)
        self.assertEqual(failed.status_code, 503)
        self.assertEqual(failed.headers["retry-after"], "5")
        self.assertEqual(data(await self.open([(b"cookie", cookie)])), data(first))
        calls = 0

        def count_query(vector, filters, k):
            nonlocal calls
            calls += 1
            return engine.local_query(vector, filters, k)

        with patch.object(gateway, "query", count_query):
            retry = await self.review(cookie, 1)
        self.assertEqual(retry.status_code, 200)
        self.assertEqual(calls, 1)
        self.assertEqual(data(retry)["revision"], 2)

    async def test_two_searches_share_one_deadline(self):
        cookie = self.cookie(await self.open())
        deadlines = []

        def query(vector, filters, k):
            deadlines.append(gateway._query_deadline.get())
            return engine.local_query(vector, filters, k)

        with patch.object(gateway, "query", query):
            response = await self.review(cookie)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(deadlines), 2)
        self.assertIsNotNone(deadlines[0])
        self.assertEqual(deadlines[0], deadlines[1])

    async def test_cancelled_worker_keeps_slot_and_cannot_publish(self):
        cookies = [self.cookie(await self.open()) for _ in range(5)]
        started = threading.Barrier(5)
        unblock = threading.Event()
        finished = threading.Barrier(5)
        seen = threading.local()

        def stalled(vector, filters, k):
            if getattr(seen, "called", False):
                return engine.local_query(vector, filters, k)
            seen.called = True
            started.wait(timeout=15)
            try:
                unblock.wait(timeout=15)
                return engine.local_query(vector, filters, k)
            finally:
                finished.wait(timeout=15)

        try:
            with patch.object(gateway, "query", stalled):
                tasks = [asyncio.create_task(self.review(c)) for c in cookies[:4]]
                await asyncio.to_thread(started.wait, 15)
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
                busy = await self.review(cookies[4])
                self.assertEqual(busy.status_code, 503)
                self.assertEqual(busy.headers["retry-after"], "5")
                self.assertIn(b"busy", busy.body)
                unblock.set()
                await asyncio.to_thread(finished.wait, 15)
        finally:
            unblock.set()
        self.assertEqual(self.counts(), (5, 0))

    async def test_stalled_workers_hold_slots_and_cannot_publish(self):
        cookies = [self.cookie(await self.open()) for _ in range(5)]
        unblock = threading.Event()
        entered = threading.Barrier(5)
        finished = threading.Barrier(5)

        def stalled(vector, filters, k):
            entered.wait(timeout=15)
            try:
                unblock.wait(timeout=15)
                return engine.local_query(vector, filters, k)
            finally:
                finished.wait(timeout=15)

        try:
            with (
                patch.object(suite.SuiteStore, "read", return_value=None),
                patch.object(gateway, "QUERY_BUDGET", 0.15),
                patch.object(gateway, "query", stalled),
            ):
                tasks = [asyncio.create_task(self.review(c)) for c in cookies[:4]]
                await asyncio.to_thread(entered.wait, 15)
                responses = await asyncio.gather(*tasks)
                self.assertTrue(all(r.status_code == 503 for r in responses))
                busy = await self.review(cookies[4])
                self.assertEqual(busy.status_code, 503)
                self.assertEqual(busy.headers["retry-after"], "5")
                self.assertIn(b"busy", busy.body)
                unblock.set()
                await asyncio.to_thread(finished.wait, 15)
        finally:
            unblock.set()
        self.assertEqual(self.counts(), (5, 0))

    async def test_get_admission_rejects_without_writes_and_is_source_scoped(self):
        self.assertEqual(server.MAX_SUITE_GETS_PER_SOURCE, 60)
        source = [(b"fly-client-ip", b"192.0.2.1")]
        with patch.object(server, "MAX_SUITE_GETS_PER_SOURCE", 2):
            for _ in range(2):
                self.assertEqual((await self.open(source)).status_code, 200)
            before = self.counts()
            rejected = await self.open(source)
            self.assertEqual(rejected.status_code, 429)
            self.assertGreaterEqual(int(rejected.headers["retry-after"]), 1)
            self.assertLessEqual(int(rejected.headers["retry-after"]), 60)
            self.assertEqual(self.counts(), before)
            self.assertEqual((await self.open([(b"fly-client-ip", b"192.0.2.2")])).status_code, 200)

    async def test_security_headers_on_rejected_request(self):
        messages = []
        sent = False

        async def receive():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": b"", "more_body": False}
            await asyncio.Event().wait()

        async def send(message):
            messages.append(message)

        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": "/api/v2/suite",
            "raw_path": b"/api/v2/suite",
            "query_string": b"",
            "root_path": "",
            "headers": [(b"host", b"localhost"), (b"origin", b"http://evil.example")],
            "client": ("127.0.0.1", 1),
            "server": ("localhost", 80),
        }
        await self.app(scope, receive, send)
        start = next(message for message in messages if message["type"] == "http.response.start")
        self.assertEqual(start["status"], 403)
        headers = dict(start["headers"])
        self.assertEqual(headers[b"x-content-type-options"], b"nosniff")
        self.assertEqual(headers[b"x-frame-options"], b"DENY")
        self.assertEqual(headers[b"cache-control"], b"no-store")
        self.assertIn(b"frame-ancestors 'none'", headers[b"content-security-policy"])

    async def test_origin_cookie_and_content_validation(self):
        self.assertEqual((await self.open([(b"origin", b"http://evil.example")])).status_code, 403)
        self.assertEqual((await self.open([(b"sec-fetch-site", b"cross-site")])).status_code, 403)
        self.assertEqual(
            (await self.open([(b"cookie", b"knitpick_session=a; knitpick_session=b")])).status_code,
            400,
        )
        cookie = self.cookie(await self.open())
        self.assertEqual(
            (await self.review(cookie, headers=[(b"origin", b"http://evil.example")])).status_code,
            403,
        )
        self.assertEqual(
            (await self.review(cookie, headers=[(b"content-type", b"text/plain")])).status_code, 415
        )
        self.assertEqual(
            (await self.review(cookie, headers=[(b"content-length", b"1025")])).status_code, 413
        )
        self.assertEqual((await self.review(b"knitpick_session=invalid")).status_code, 404)
        self.assertEqual(self.counts(), (1, 0))

    async def test_expiry_and_capacity_evict_empty_but_not_saved(self):
        with patch.object(suite, "MAX_SUITES", 1):
            old = self.cookie(await self.open())
            new = self.cookie(await self.open())
            self.assertNotEqual(old, new)
            self.assertEqual((await self.review(old)).status_code, 404)
            with patch.object(gateway, "query", engine.local_query):
                self.assertEqual((await self.review(new)).status_code, 200)
            full = await self.open()
            self.assertEqual(full.status_code, 503)
            self.assertEqual(full.headers["retry-after"], "5")
            with closing(sqlite3.connect(self.db)) as db, db:
                db.execute("UPDATE suites_v2 SET touched=0")
            self.assertEqual((await self.review(new, 1)).status_code, 404)
            self.assertEqual((await self.open()).status_code, 200)

    async def test_v1_cookie_enrolls_in_v2(self):
        body = b'{"sample":0}'
        with patch.object(gateway, "query", engine.local_query):
            v1 = await self.v1(request("POST", "/api/runs", body))
        self.assertEqual(v1.status_code, 200)
        cookie = self.cookie(v1)
        v2 = await self.open([(b"cookie", cookie)])
        self.assertEqual(v2.status_code, 200)
        self.assertEqual(self.cookie(v2), cookie)
        self.assertEqual(data(v2), {"revision": 0, "receipt": None})

    async def test_evicted_token_cannot_be_resurrected_by_v1(self):
        with patch.object(suite, "MAX_SUITES", 1):
            old = self.cookie(await self.open())
            new = self.cookie(await self.open())
            self.assertNotEqual(old, new)
            self.assertEqual((await self.review(old)).status_code, 404)
            with patch.object(gateway, "query", engine.local_query):
                v1 = await self.v1(
                    request("POST", "/api/runs", b'{"sample":0}', [(b"cookie", old)])
                )
            self.assertEqual(v1.status_code, 200)
            self.assertEqual(self.cookie(v1), old)
            reopened = await self.open([(b"cookie", old)])
            self.assertEqual(reopened.status_code, 200)
            self.assertNotEqual(self.cookie(reopened), old)
            self.assertEqual((await self.review(old)).status_code, 404)
