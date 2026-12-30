"""Offline contract tests for the opt-in gateway hedge."""

import json
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from knitpick import gateway


class HedgingTest(unittest.TestCase):
    def setUp(self):
        self.release = threading.Event()
        self.lock = threading.Lock()
        self.calls = []
        self.prefix = patch.object(gateway, "_prefix", return_value="/gateway/test")
        self.prefix.start()
        self.addCleanup(self.prefix.stop)
        self.addCleanup(self.release.set)

    @staticmethod
    def validate(ids, filters):
        known = {"a": "tree", "b": "tree", "c": "star"}
        return (
            len(ids) == 2
            and len(set(ids)) == 2
            and all(known.get(i) == filters["motif"] for i in ids)
        )

    def query(self, seconds=2.5, search=1):
        return gateway.hedged_query(
            [0.25, 0.75],
            {"motif": "tree"},
            2,
            deadline=time.monotonic() + seconds,
            validate=self.validate,
            search=search,
        )

    def record(self, target, body, timeout, deadline, attempt):
        with self.lock:
            self.calls.append((time.monotonic(), target, body, timeout, deadline, attempt))
        return attempt

    @staticmethod
    def response(*ids):
        return {"matches": [{"id": i} for i in ids]}

    def test_fast_win_has_no_redundant_attempt(self):
        def attempt(*args):
            self.record(*args)
            return self.response("a", "b")

        with patch.object(gateway, "_attempt", side_effect=attempt):
            self.assertEqual(self.query(), ["a", "b"])
            self.assertFalse(self.release.wait(0.65))
        self.assertEqual(len(self.calls), 1)
        _, target, body, timeout, deadline, _ = self.calls[0]
        self.assertEqual(target, "/gateway/test" + gateway.QUERY)
        self.assertEqual(
            json.loads(body),
            {
                "namespace": gateway.NAMESPACE,
                "vector": [0.25, 0.75],
                "topK": 2,
                "filter": {"motif": {"$eq": "tree"}},
                "includeMetadata": False,
                "includeValues": False,
            },
        )
        self.assertLessEqual(timeout, 3)
        self.assertLessEqual(timeout, deadline - self.calls[0][0] + 0.05)

    def test_slow_discovery_does_not_start_redundant_attempt(self):
        def prefix():
            time.sleep(0.55)
            return "/gateway/test"

        def attempt(*args):
            self.record(*args)
            return self.response("a", "b")

        with (
            patch.object(gateway, "_prefix", side_effect=prefix),
            patch.object(gateway, "_attempt", side_effect=attempt),
        ):
            self.assertEqual(self.query(), ["a", "b"])
            self.assertFalse(self.release.wait(0.65))
        self.assertEqual(len(self.calls), 1)

    def test_invalid_results_then_valid_use_same_payload(self):
        # Shape, count, duplicates, unknown IDs and filter mismatches must all fail.
        for bad in (
            {"matches": "bad"},
            self.response("a"),
            self.response("a", "a"),
            self.response("a", "unknown"),
            self.response("a", "c"),
            {"matches": [{"id": "a"}, {"id": 3}]},
        ):
            with self.subTest(bad=bad):
                self.calls.clear()

                def attempt(*args, bad=bad):
                    number = self.record(*args)
                    return bad if number == 1 else self.response("b", "a")

                with patch.object(gateway, "_attempt", side_effect=attempt):
                    self.assertEqual(self.query(search=2), ["b", "a"])
                self.assertEqual(len(self.calls), 2)
                self.assertEqual(self.calls[0][1:3], self.calls[1][1:3])

    def test_delayed_first_attempt_beats_second(self):
        second_started = threading.Event()

        def attempt(*args):
            number = self.record(*args)
            if number == 1:
                self.assertTrue(second_started.wait(1.2))
                return self.response("a", "b")
            second_started.set()
            self.release.wait(3)
            return self.response("b", "a")

        with patch.object(gateway, "_attempt", side_effect=attempt):
            start = time.monotonic()
            self.assertEqual(self.query(), ["a", "b"])
            self.assertLess(time.monotonic() - start, 1.2)
        self.assertEqual(len(self.calls), 2)

    def test_third_wins_while_first_two_stall_at_scheduled_offsets(self):
        def attempt(*args):
            number = self.record(*args)
            if number < 3:
                self.release.wait(4)
            return self.response("a", "b")

        with patch.object(gateway, "_attempt", side_effect=attempt):
            start = time.monotonic()
            self.assertEqual(self.query(seconds=3), ["a", "b"])
            elapsed = time.monotonic() - start
        self.assertLess(elapsed, 2.3)
        self.assertEqual(len(self.calls), 3)
        offsets = [call[0] - self.calls[0][0] for call in self.calls]
        self.assertTrue(0.4 <= offsets[1] <= 0.85, offsets)
        self.assertTrue(1.35 <= offsets[2] <= 1.9, offsets)
        self.assertEqual(len({call[2] for call in self.calls}), 1)
        self.assertTrue(
            all(call[3] <= 3 and call[3] <= call[4] - call[0] + 0.05 for call in self.calls)
        )

    def test_permanent_refusal_stops_launches(self):
        def attempt(*args):
            self.record(*args)
            raise gateway.ConnectorError("Pinecone refused the request (HTTP 302).")

        with patch.object(gateway, "_attempt", side_effect=attempt):
            with self.assertRaises(gateway.ConnectorError):
                self.query()
            self.release.wait(0.65)
        self.assertEqual(len(self.calls), 1)

    def test_deadline_returns_promptly_and_cancels_future_launches(self):
        def attempt(*args):
            self.record(*args)
            self.release.wait(3)
            return self.response("a", "b")

        with patch.object(gateway, "_attempt", side_effect=attempt):
            start = time.monotonic()
            with self.assertRaises((gateway.ConnectorError, TimeoutError)):
                self.query(seconds=0.2)
            self.assertLess(time.monotonic() - start, 0.8)
            self.release.wait(0.6)
        self.assertEqual(len(self.calls), 1)

    def test_abandoned_attempts_hold_process_capacity(self):
        started = threading.Event()

        def attempt(*args):
            self.record(*args)
            if len(self.calls) >= 12:
                started.set()
            self.release.wait(4)
            return self.response("a", "b")

        def abandoned():
            try:
                self.query(seconds=0.4)
            except (gateway.ConnectorError, TimeoutError):
                return
            self.fail("stalled attempt returned before deadline")

        with (
            patch.object(gateway, "_attempt", side_effect=attempt),
            ThreadPoolExecutor(max_workers=12) as pool,
        ):
            futures = [pool.submit(abandoned) for _ in range(12)]
            try:
                self.assertTrue(started.wait(1.5))
                for future in futures:
                    future.result(timeout=1.5)
                with self.assertRaises((gateway.ConnectorError, TimeoutError)):
                    self.query(seconds=0.2)
                self.assertEqual(len(self.calls), 12)
            finally:
                self.release.set()


if __name__ == "__main__":
    unittest.main()
