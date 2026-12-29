"""Exercise the HTTP handler with a stalled retrieval and real SQLite."""

import asyncio
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from fastapi import Request

from knitpick import engine, gateway, server


def request():
    body = b'{"sample":0}'

    async def receive():
        return {"type": "http.request", "body": body}

    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/runs",
            "scheme": "http",
            "headers": [
                (b"host", b"localhost"),
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
            ],
        },
        receive,
    )


class TimeoutTest(unittest.IsolatedAsyncioTestCase):
    async def test_slow_calls_hold_capacity_but_cannot_save_a_late_result(self):
        unblock = threading.Event()

        def stalled(vector, filters, k):
            unblock.wait(3)
            return engine.local_query(vector, filters, k)

        with tempfile.TemporaryDirectory() as temp:
            db_path = Path(temp) / "runs.sqlite3"
            app = server.build_app(db_path)
            post = next(
                route.endpoint
                for route in app.routes
                if route.path == "/api/runs" and "POST" in route.methods
            )
            try:
                with (
                    patch.object(gateway, "QUERY_BUDGET", 0.2),
                    patch.object(gateway, "query", stalled),
                ):
                    responses = await asyncio.gather(*(post(request()) for _ in range(4)))
                    for response in responses:
                        self.assertEqual(response.status_code, 503)
                        self.assertNotIn(b"scores", response.body)
                    full = await post(request())
                    self.assertIn(b"busy", full.body)
            finally:
                unblock.set()
            with patch.object(gateway, "query", engine.local_query):
                for _ in range(100):
                    await asyncio.sleep(0.02)
                    response = await post(request())
                    if response.status_code == 200:
                        break
                self.assertEqual(response.status_code, 200)
            with closing(sqlite3.connect(db_path)) as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM receipts").fetchone()[0], 1)
