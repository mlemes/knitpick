"""Focused v2 integration coverage for opt-in hedged retrieval."""

import asyncio
import json
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from test_v2_limits import data, request

from knitpick import engine, gateway, server, suite


class HedgedAPI(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "test.sqlite"
        app = server.build_app(self.db, hedge=True)
        self.get = next(r.endpoint for r in app.routes if r.path == "/api/v2/suite")
        self.post = next(r.endpoint for r in app.routes if r.path == "/api/v2/reviews")

    async def open(self, cookie=None):
        headers = [(b"cookie", cookie)] if cookie else ()
        return await self.get(request(headers=headers))

    async def review(self, cookie):
        body = json.dumps({"sample": 0, "revision": 0, "action": "compare"}).encode()
        return await self.post(request("POST", "/api/v2/reviews", body, [(b"cookie", cookie)]))

    def state(self):
        with closing(sqlite3.connect(self.db)) as db:
            return (
                db.execute("SELECT revision FROM suites_v2").fetchone()[0],
                db.execute("SELECT COUNT(*) FROM decisions_v2").fetchone()[0],
            )

    async def test_invalid_then_valid_and_late_loser_cannot_change_saved_review(self):
        cookie = (await self.open()).headers["set-cookie"].split(";", 1)[0].encode()
        lock = threading.Lock()
        calls = {}
        deadlines = []
        release = threading.Event()
        late_done = threading.Event()
        saves = []
        original_save = suite.SuiteStore.save

        def save(store, *args):
            saves.append(args)
            return original_save(store, *args)

        def attempt(target, body, timeout, deadline, number):
            payload = json.loads(body)
            filters = {key: value["$eq"] for key, value in payload["filter"].items()}
            ids = engine.local_query(payload["vector"], filters, payload["topK"])
            with lock:
                group = calls.setdefault(body, [])
                group.append((target, timeout, deadline, number))
                index = len(calls)
                ordinal = len(group)
                deadlines.append(deadline)
            if index == 1 and ordinal == 1:
                ids[0] = "unknown-catalog-id"
            elif index == 2 and ordinal == 1:
                try:
                    release.wait(5)
                finally:
                    late_done.set()
            return {"matches": [{"id": item} for item in ids]}

        try:
            with (
                patch.object(gateway, "_prefix", return_value="/test"),
                patch.object(gateway, "_attempt", side_effect=attempt),
                patch.object(suite.SuiteStore, "save", new=save),
            ):
                response = await self.review(cookie)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(data(response)["revision"], 1)
                self.assertEqual(len(calls), 2)
                self.assertEqual([len(group) for group in calls.values()], [2, 2])
                self.assertTrue(all(0 < call[1] <= 3 for group in calls.values() for call in group))
                self.assertTrue(all(value == deadlines[0] for value in deadlines))
                self.assertEqual(len(saves), 1)
                self.assertEqual(self.state(), (1, 1))
                release.set()
                self.assertTrue(await asyncio.to_thread(late_done.wait, 5))
                for _ in range(2):
                    self.assertEqual(data(await self.open(cookie)), data(response))
                self.assertEqual(len(saves), 1)
                self.assertEqual(self.state(), (1, 1))
        finally:
            release.set()

    async def test_deadline_discards_late_result_without_save(self):
        cookie = (await self.open()).headers["set-cookie"].split(";", 1)[0].encode()
        release = threading.Event()
        finished = threading.Event()

        def attempt(target, body, timeout, deadline, number):
            payload = json.loads(body)
            filters = {key: value["$eq"] for key, value in payload["filter"].items()}
            try:
                release.wait(5)
                ids = engine.local_query(payload["vector"], filters, payload["topK"])
                return {"matches": [{"id": item} for item in ids]}
            finally:
                finished.set()

        try:
            with (
                patch.object(gateway, "QUERY_BUDGET", 0.3),
                patch.object(gateway, "_prefix", return_value="/test"),
                patch.object(gateway, "_attempt", side_effect=attempt),
                patch.object(suite.SuiteStore, "save", autospec=True) as save,
            ):
                response = await self.review(cookie)
                self.assertEqual(response.status_code, 503)
                self.assertEqual(self.state(), (0, 0))
                release.set()
                self.assertTrue(await asyncio.to_thread(finished.wait, 5))
                self.assertEqual(data(await self.open(cookie)), {"revision": 0, "receipt": None})
                self.assertEqual(self.state(), (0, 0))
                save.assert_not_called()
        finally:
            release.set()
