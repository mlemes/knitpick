import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from knitpick.server import ReceiptStore


class StorageTests(unittest.TestCase):
    def test_earliest_receipt_expires_first(self):
        with tempfile.TemporaryDirectory() as folder, patch("knitpick.server.MAX_RECEIPTS", 2):
            db = ReceiptStore(Path(folder) / "runs.db")
            for i in range(3):
                db.put(str(i), "alice", {"case": i})
            self.assertIsNone(db.get("0", "alice"))
            self.assertIsNone(db.get("1", "bob"))
            self.assertEqual(db.get("1", "alice"), {"case": 1})
            self.assertEqual(db.get("2", "alice"), {"case": 2})

    def test_burst_from_one_browser_does_not_evict_another(self):
        with tempfile.TemporaryDirectory() as folder, patch("knitpick.server.MAX_PER_SESSION", 1):
            db = ReceiptStore(Path(folder) / "runs.db")
            db.put("a", "alice", {"case": 0})
            db.put("b", "bob", {"case": 1})
            db.put("c", "bob", {"case": 2})
            self.assertEqual(db.get("a", "alice"), {"case": 0})
            self.assertIsNone(db.get("b", "bob"))
            self.assertEqual(db.get("c", "bob"), {"case": 2})
